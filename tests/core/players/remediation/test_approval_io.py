"""Bounded strict local review I/O and no-connectivity sealing/validation CLI."""

import importlib.util
import json
import socket
from pathlib import Path

import psycopg
import pytest
import sqlalchemy

from nfl_quant.core.players import identity
from nfl_quant.core.players.remediation import approval_io
from nfl_quant.core.players.remediation.approval import seal_approval
from nfl_quant.core.players.remediation.approval_contract import ApprovalValidationError
from nfl_quant.core.players.remediation.approval_validation import (
    validate_approval,
    validate_validation_report,
)

from .approval_fixtures import authored_review, plan_for

SCRIPT = Path(__file__).parents[4] / "scripts/core/validate_player_identity_remediation_approval.py"


def cli():
    spec = importlib.util.spec_from_file_location("offline_approval_cli", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def inputs(tmp_path, scenario="attachment"):
    plan = plan_for(tmp_path, scenario)
    draft = authored_review(plan)
    plan_path, review_path = tmp_path / "plan.json", tmp_path / "review.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    review_path.write_text(json.dumps(draft), encoding="utf-8")
    return plan, draft, plan_path, review_path


@pytest.mark.parametrize(
    "kind", ["duplicate", "nan", "infinity", "overflow", "invalid_utf8", "bad_json"]
)
def test_strict_local_review_json_rejects_invalid_serializations(tmp_path, kind):
    _, draft, _, path = inputs(tmp_path)
    rendered = json.dumps(draft)
    if kind == "duplicate":
        rendered = rendered.replace('"source_id": 1', '"source_id": 1, "source_id": 1')
    elif kind in {"nan", "infinity", "overflow"}:
        rendered = rendered.replace(
            '"source_id": 1',
            '"source_id": ' + {"nan": "NaN", "infinity": "Infinity", "overflow": "1e999"}[kind],
        )
    elif kind == "bad_json":
        rendered = "{"
    if kind == "invalid_utf8":
        path.write_bytes(b"\xff")
    else:
        path.write_text(rendered, encoding="utf-8")
    with pytest.raises(ApprovalValidationError):
        approval_io.load_artifact(path, kind="review")


@pytest.mark.parametrize(
    "kind,constant", [("plan", "MAX_PLAN_BYTES"), ("review", "MAX_REVIEW_BYTES")]
)
def test_file_bounds_reject_overflow_without_truncation(tmp_path, monkeypatch, kind, constant):
    path = tmp_path / "large.json"
    path.write_bytes(b" " * 17)
    monkeypatch.setattr(approval_io, constant, 16)
    with pytest.raises(ApprovalValidationError, match="APPROVAL_INPUT_LIMIT"):
        approval_io.load_artifact(path, kind=kind)


def test_oversized_formatted_output_is_rejected_before_creating_a_file(tmp_path, monkeypatch):
    monkeypatch.setattr(approval_io, "MAX_REVIEW_BYTES", 8)
    output = tmp_path / "oversized.json"
    with pytest.raises(ApprovalValidationError, match="APPROVAL_OUTPUT_LIMIT"):
        approval_io.save_artifact(output, {"text": "too large"})
    assert not output.exists()


def test_valid_serialized_plan_can_exceed_the_discovery_file_limit(tmp_path):
    from nfl_quant.core.players.remediation.plan_contract import MAX_INPUT_BYTES

    plan, _, path, _ = inputs(tmp_path)
    with path.open("wb") as handle:
        handle.write(b" " * (MAX_INPUT_BYTES + 1))
        handle.write(json.dumps(plan).encode("utf-8"))
    loaded = approval_io.load_artifact(path, kind="plan")
    assert loaded == plan
    assert validate_approval(loaded, seal_approval(loaded, authored_review(loaded)))[
        "complete_batch_review_eligible"
    ]


@pytest.mark.parametrize("case", ["depth", "nonfinite", "surrogate", "non_json"])
def test_pure_api_preserves_scalar_unicode_and_recursion_protections(tmp_path, case):
    plan, draft, _, _ = inputs(tmp_path)
    if case == "depth":
        value = None
        for _ in range(40):
            value = [value]
        draft["unexpected"] = value
    elif case == "nonfinite":
        draft["review_reference"] = float("nan")
    elif case == "surrogate":
        draft["review_reference"] = "\ud800"
    else:
        draft["decisions"] = tuple(draft["decisions"])
    with pytest.raises(ApprovalValidationError):
        seal_approval(plan, draft)


@pytest.mark.parametrize(
    "args,code",
    [
        ([], 2),
        (["--help"], 0),
        (["seal", "--help"], 0),
        (["validate", "--help"], 0),
        (["seal"], 2),
        (["validate"], 2),
        (["seal", "--plan", "p", "--manifest", "m", "--output", "o", "--apply"], 2),
        (["seal", "--plan", "p", "--manifest", "m", "--output", "o", "--approve-all"], 2),
        (["seal", "--plan", "p", "--manifest", "m", "--output", "o", "--force"], 2),
        (["validate", "--plan", "p", "--approval", "a", "--output", "o", "--source-id", "1"], 2),
        (["validate", "--plan", "p", "--approval", "a", "--output", "o", "--gsis", "*"], 2),
        (["validate", "--plan", "p", "--approval", "a", "--output", "o", "--database-url", "x"], 2),
    ],
)
def test_cli_has_no_apply_override_subset_or_database_interface(args, code):
    with pytest.raises(SystemExit) as exc:
        cli().main(args)
    assert exc.value.code == code


def test_core_and_cli_work_with_database_network_and_playerstore_tripwires(
    tmp_path, monkeypatch, capsys
):
    plan, draft, plan_path, review_path = inputs(tmp_path, "split")
    saved_inputs = plan_path.read_bytes(), review_path.read_bytes()

    def forbidden(*args, **kwargs):
        raise BaseException("Approval validation attempted operational or external access")

    monkeypatch.setattr(sqlalchemy, "create_engine", forbidden)
    monkeypatch.setattr(sqlalchemy.engine.Engine, "__init__", forbidden)
    monkeypatch.setattr(sqlalchemy.engine.Engine, "connect", forbidden)
    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(identity.PlayerStore, "__init__", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    approval = seal_approval(plan, draft)
    expected = validate_approval(plan, approval)
    sealed_path, report_path = tmp_path / "sealed.json", tmp_path / "validation.json"
    module = cli()
    assert (
        module.main(
            [
                "seal",
                "--plan",
                str(plan_path),
                "--manifest",
                str(review_path),
                "--output",
                str(sealed_path),
            ]
        )
        == 0
    )
    assert (
        module.main(
            [
                "validate",
                "--plan",
                str(plan_path),
                "--approval",
                str(sealed_path),
                "--output",
                str(report_path),
            ]
        )
        == 0
    )
    report = approval_io.load_artifact(report_path, kind="review")
    assert report == expected
    assert b"\r\n" not in report_path.read_bytes()
    assert report_path.stat().st_size <= approval_io.MAX_REVIEW_BYTES
    validate_validation_report(plan, approval, report)
    assert saved_inputs == (plan_path.read_bytes(), review_path.read_bytes())
    assert "no operational authorization" in capsys.readouterr().out


@pytest.mark.parametrize("command", ["seal", "validate"])
@pytest.mark.parametrize("collision", ["plan", "review", "existing", "race", "missing_parent"])
def test_cli_preserves_inputs_and_reports_delivery_failures(
    tmp_path, command, collision, monkeypatch, capsys
):
    plan, draft, plan_path, review_path = inputs(tmp_path)
    if command == "validate":
        review_path.write_text(json.dumps(seal_approval(plan, draft)), encoding="utf-8")
    original = plan_path.read_bytes(), review_path.read_bytes()
    output = tmp_path / "output.json"
    if collision == "plan":
        output = plan_path
    elif collision == "review":
        output = review_path
    elif collision == "existing":
        output.write_text("preserve", encoding="utf-8")
    elif collision == "missing_parent":
        output = tmp_path / "absent" / "output.json"
    module = cli()
    if collision == "race":
        real_save = module.save_artifact

        def race(path, artifact):
            path.write_text("racing file", encoding="utf-8")
            return real_save(path, artifact)

        monkeypatch.setattr(module, "save_artifact", race)
    flag = "--manifest" if command == "seal" else "--approval"
    assert (
        module.main(
            [command, "--plan", str(plan_path), flag, str(review_path), "--output", str(output)]
        )
        == 1
    )
    captured = capsys.readouterr()
    assert "delivery not confirmed" in captured.err and "artifact saved" not in captured.out
    assert original == (plan_path.read_bytes(), review_path.read_bytes())
    if collision == "existing":
        assert output.read_text() == "preserve"
    elif collision == "race":
        assert output.read_text() == "racing file"


def test_valid_noneligible_review_data_is_saved_with_exit_zero(tmp_path):
    plan, draft, plan_path, review_path = inputs(tmp_path, "invalid_block")
    sealed_path, report_path = tmp_path / "sealed.json", tmp_path / "report.json"
    module = cli()
    assert (
        module.main(
            [
                "seal",
                "--plan",
                str(plan_path),
                "--manifest",
                str(review_path),
                "--output",
                str(sealed_path),
            ]
        )
        == 0
    )
    assert (
        module.main(
            [
                "validate",
                "--plan",
                str(plan_path),
                "--approval",
                str(sealed_path),
                "--output",
                str(report_path),
            ]
        )
        == 0
    )
    assert not approval_io.load_artifact(report_path, kind="review")[
        "complete_batch_review_eligible"
    ]
