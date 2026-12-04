"""Strict local JSON, exclusive output delivery, CLI arguments and offline tripwires."""

import importlib.util
import json
import socket
from pathlib import Path

import psycopg
import pytest
import sqlalchemy

from nfl_quant.core.players import identity
from nfl_quant.core.players.remediation import plan_io
from nfl_quant.core.players.remediation.plan_contract import PlanValidationError
from nfl_quant.core.players.remediation.plan_validation import validate_plan
from nfl_quant.core.players.remediation.planner import build_plan

from .planner_fixtures import integrated_report

SCRIPT = Path(__file__).parents[4] / "scripts/core/plan_player_identity_remediation.py"


def cli():
    spec = importlib.util.spec_from_file_location("offline_remediation_planner_cli", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def input_file(tmp_path):
    report = integrated_report(tmp_path)
    path = tmp_path / "discovery.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    return path, report


@pytest.mark.parametrize(
    "kind", ["duplicate", "nan", "infinity", "overflow", "invalid_utf8", "bad_json"]
)
def test_strict_local_json_rejects_ambiguous_or_nonfinite_inputs(tmp_path, kind):
    path, report = input_file(tmp_path)
    rendered = json.dumps(report)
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
    with pytest.raises(PlanValidationError):
        plan_io.load_discovery(path)


def test_input_size_is_bounded(tmp_path, monkeypatch):
    path, _ = input_file(tmp_path)
    monkeypatch.setattr(plan_io, "MAX_INPUT_BYTES", 16)
    with pytest.raises(PlanValidationError, match="PLANNER_INPUT_LIMIT"):
        plan_io.load_discovery(path)


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--help"],
        ["--apply"],
        ["--source-id", "1"],
        ["--gsis", "00-0000001"],
        ["--approval", "x"],
        ["--discovery", "x", "--output", "y", "--latest"],
    ],
)
def test_cli_argument_contract(args):
    with pytest.raises(SystemExit) as exc:
        cli().main(args)
    assert exc.value.code == (0 if args == ["--help"] else 2)


def test_cli_and_core_succeed_with_database_and_network_tripwires(tmp_path, monkeypatch, capsys):
    path, report = input_file(tmp_path)
    original = path.read_bytes()

    def forbidden(*args, **kwargs):
        raise BaseException("Offline planner attempted database/network/PlayerStore access")

    monkeypatch.setattr(sqlalchemy, "create_engine", forbidden)
    monkeypatch.setattr(sqlalchemy.engine.Engine, "connect", forbidden)
    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(identity.PlayerStore, "__init__", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    first = build_plan(report)
    validate_plan(first, report)
    output = tmp_path / "new-plan.json"
    assert cli().main(["--discovery", str(path), "--output", str(output)]) == 0
    saved = plan_io.load_discovery(output)
    validate_plan(saved, report)
    assert saved["plan_fingerprint"] == first["plan_fingerprint"]
    assert path.read_bytes() == original
    assert "no operational authorization" in capsys.readouterr().out


@pytest.mark.parametrize("kind", ["same", "existing", "missing_parent", "race"])
def test_cli_preserves_existing_files_and_reports_failed_delivery(
    tmp_path, kind, monkeypatch, capsys
):
    path, _ = input_file(tmp_path)
    original = path.read_bytes()
    module = cli()
    output = tmp_path / "output.json"
    if kind == "same":
        output = path
    elif kind == "existing":
        output.write_text("preserve", encoding="utf-8")
    elif kind == "missing_parent":
        output = tmp_path / "missing" / "output.json"
    elif kind == "race":
        real_save = module.save_plan

        def race(destination, plan):
            destination.write_text("racing-file", encoding="utf-8")
            return real_save(destination, plan)

        monkeypatch.setattr(module, "save_plan", race)
    assert module.main(["--discovery", str(path), "--output", str(output)]) == 1
    captured = capsys.readouterr()
    assert "delivery not confirmed" in captured.err and "plan saved" not in captured.out
    assert path.read_bytes() == original
    if kind == "existing":
        assert output.read_text() == "preserve"
    if kind == "race":
        assert output.read_text() == "racing-file"


def test_paths_and_display_format_do_not_affect_plan_identity(tmp_path):
    path, report = input_file(tmp_path)
    copy = tmp_path / "another-discovery.json"
    copy.write_text(json.dumps(report, indent=4, sort_keys=True), encoding="utf-8")
    fingerprints = []
    for index, source in enumerate((path, copy)):
        output = tmp_path / f"plan-{index}.json"
        assert cli().main(["--discovery", str(source), "--output", str(output)]) == 0
        fingerprints.append(plan_io.load_discovery(output)["plan_fingerprint"])
    assert len(set(fingerprints)) == 1
