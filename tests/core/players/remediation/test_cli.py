"""No write flags; exclusive output persistence and sanitized failures."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from .conftest import A


def cli(monkeypatch, engine, evidence_path, extra=()):
    path = (
        Path(__file__).resolve().parents[4] / "scripts/core/discover_player_identity_remediation.py"
    )
    spec = importlib.util.spec_from_file_location("discovery_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "discover",
            "--source-id",
            "1",
            "--selection",
            "2024:53",
            "--gsis",
            A,
            "--evidence-manifest",
            str(evidence_path),
            *extra,
        ],
    )
    return module


@pytest.mark.parametrize(
    "flag",
    [
        "--apply",
        "--approval",
        "--force",
        "--approve-all",
        "--auto-remediate",
        "--latest",
        "--ignore-dependencies",
        "--ignore-conflicts",
    ],
)
def test_forbidden_flags(monkeypatch, engine, evidence_path, flag):
    module = cli(monkeypatch, engine, evidence_path, [flag])
    with pytest.raises(SystemExit) as exc:
        module.main()
    assert exc.value.code == 2 and not engine.calls


def test_json_stdout_only(monkeypatch, engine, evidence_path, capsys):
    assert cli(monkeypatch, engine, evidence_path).main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["counts"]["blocked_candidates"] == 1


def test_output_summary_and_exclusive_creation(
    monkeypatch, engine, evidence_path, tmp_path, capsys
):
    output = tmp_path / "discovery.json"
    module = cli(monkeypatch, engine, evidence_path, ["--output", str(output)])
    assert module.main() == 0
    saved = output.read_bytes()
    report = json.loads(saved)
    stdout = capsys.readouterr().out
    assert report["discovery_fingerprint"] in stdout and "BLOCK" in stdout
    assert '"evidence_inventory"' not in stdout
    assert module.main() == 1 and output.read_bytes() == saved


def test_output_cannot_overwrite_evidence(monkeypatch, engine, evidence_path):
    saved = evidence_path.read_bytes()
    assert cli(monkeypatch, engine, evidence_path, ["--output", str(evidence_path)]).main() == 1
    assert evidence_path.read_bytes() == saved and not engine.calls


def test_invalid_evidence_sanitized(monkeypatch, engine, evidence_path, capsys):
    evidence_path.write_text('{"SECRET":NaN}')
    assert cli(monkeypatch, engine, evidence_path).main() == 1
    captured = capsys.readouterr()
    assert not captured.out and "SECRET" not in captured.err


def test_persistence_failure_is_distinct(monkeypatch, engine, evidence_path, tmp_path, capsys):
    output = tmp_path / "missing-parent" / "report.json"
    assert cli(monkeypatch, engine, evidence_path, ["--output", str(output)]).main() == 1
    assert "Discovery completed; report persistence failed" in capsys.readouterr().err
