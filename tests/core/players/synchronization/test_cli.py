"""CLI default discovery, scope checks and safe errors, without operational execution."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from .conftest import approval_for


def cli():
    path = Path(__file__).resolve().parents[4] / "scripts/core/sync_player_identities.py"
    spec = importlib.util.spec_from_file_location("identity_sync_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_default_export_and_explicit_apply(engine, monkeypatch, tmp_path):
    module = cli()
    output = tmp_path / "plan.json"
    base = ["sync", "--source-id", "1", "--selection", "2024:53"]
    monkeypatch.setattr(sys, "argv", base + ["--output", str(output)])
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    assert module.main() == 0 and not engine.inputs["players"]
    plan = json.loads(output.read_text())
    approval = tmp_path / "approval.json"
    approval.write_text(json.dumps(approval_for(plan)))
    monkeypatch.setattr(
        sys, "argv", base + ["--apply", "--plan", str(output), "--approval", str(approval)]
    )
    assert module.main() == 0 and len(engine.inputs["players"]) == 1


def test_output_saves_complete_json_and_prints_summary(engine, monkeypatch, tmp_path, capsys):
    module = cli()
    output = tmp_path / "plan.json"
    monkeypatch.setattr(
        sys, "argv", ["sync", "--source-id", "1", "--selection", "2024:53", "--output", str(output)]
    )
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    assert module.main() == 0
    document = json.loads(output.read_text())
    assert document["snapshot"]["rows"] and document["candidates"][0]["rows"]
    stdout = capsys.readouterr().out
    for expected in (
        str(output),
        document["plan_fingerprint"],
        "season 2024 / run 53",
        "Source rows: 1",
        "Anonymous rows: 0",
        "Candidates: 1",
        "Blocked candidates: 0",
        "read-only preflight",
    ):
        assert expected in stdout
    assert '"snapshot"' not in stdout and '"raw_player_stats_id"' not in stdout


def test_no_output_retains_json_stdout(engine, monkeypatch, capsys):
    module = cli()
    monkeypatch.setattr(sys, "argv", ["sync", "--source-id", "1", "--selection", "2024:53"])
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    assert module.main() == 0
    assert json.loads(capsys.readouterr().out)["snapshot"]["rows"]


def test_report_write_failure_does_not_claim_database_rollback(
    engine, monkeypatch, tmp_path, capsys
):
    from .conftest import plan_for

    module = cli()
    plan = plan_for(engine)
    plan_path, approval_path = tmp_path / "plan.json", tmp_path / "approval.json"
    plan_path.write_text(json.dumps(plan))
    approval_path.write_text(json.dumps(approval_for(plan)))
    output = tmp_path / "report.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "sync",
            "--source-id",
            "1",
            "--selection",
            "2024:53",
            "--apply",
            "--plan",
            str(plan_path),
            "--approval",
            str(approval_path),
            "--output",
            str(output),
        ],
    )
    monkeypatch.setattr(module, "build_engine", lambda: engine)

    def fail_write(*args, **kwargs):
        raise OSError("SECRET filesystem details")

    monkeypatch.setattr(Path, "write_text", fail_write)
    assert module.main() == 1
    assert len(engine.inputs["players"]) == 1 and engine.audits
    stdout = capsys.readouterr().out
    assert "Transaction committed: True" in stdout
    assert "Output NOT saved:" in stdout and "Do not infer rollback" in stdout
    assert "Output saved:" not in stdout and "SECRET" not in stdout


@pytest.mark.parametrize(
    "extra", [["--apply"], ["--approval", "a"], ["--plan", "p"], ["--selection", "bad"]]
)
def test_invalid_args_no_engine(monkeypatch, extra):
    module = cli()
    monkeypatch.setattr(sys, "argv", ["sync", "--source-id", "1", "--selection", "2024:53"] + extra)
    with pytest.raises(SystemExit):
        module.parse_args()


def test_database_error_sanitized(monkeypatch, capsys):
    module = cli()
    monkeypatch.setattr(sys, "argv", ["sync", "--source-id", "1", "--selection", "2024:53"])

    def fail():
        raise RuntimeError("postgres://user:SECRET@host/db")

    monkeypatch.setattr(module, "build_engine", fail)
    assert module.main() == 1
    assert "SECRET" not in capsys.readouterr().out


def test_duplicate_json_keys_rejected(tmp_path):
    module = cli()
    path = tmp_path / "bad.json"
    path.write_text('{"plan_fingerprint":"a","plan_fingerprint":"b"}')
    with pytest.raises(ValueError, match="Duplicate"):
        module.read_json(path)


def test_scope_mismatch_never_connects(engine, monkeypatch, tmp_path):
    from .conftest import plan_for

    module = cli()
    plan = plan_for(engine)
    plan_path, approval_path = tmp_path / "plan.json", tmp_path / "approval.json"
    plan_path.write_text(json.dumps(plan))
    approval_path.write_text(json.dumps(approval_for(plan)))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "sync",
            "--source-id",
            "2",
            "--selection",
            "2024:53",
            "--apply",
            "--plan",
            str(plan_path),
            "--approval",
            str(approval_path),
        ],
    )

    def unexpected():
        raise AssertionError("Must not connect")

    monkeypatch.setattr(module, "build_engine", unexpected)
    assert module.main() == 1
