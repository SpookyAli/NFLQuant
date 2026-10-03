import importlib.util
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from .test_readiness import assess, population


@pytest.fixture
def cli():
    path = (
        Path(__file__).resolve().parents[3]
        / "scripts/modeling/validate_spread_home_margin_champion_readiness.py"
    )
    spec = importlib.util.spec_from_file_location("readiness_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("failure", [False, True, "exception"])
def test_exit_disposal_and_report(cli, monkeypatch, capsys, failure):
    rows = population()
    if failure:
        rows[4] = []
    engine = Mock()
    factory = Mock(return_value=engine)
    checker = Mock(return_value=assess(rows))
    if failure == "exception":
        checker.side_effect = ValueError("contract drift")
    monkeypatch.setattr(cli, "build_engine", factory)
    monkeypatch.setattr(cli, "validate_readiness", checker)
    monkeypatch.setattr(sys, "argv", ["run", "--season", "2026", "--week", "5"])
    assert cli.main() == (1 if failure else 0)
    factory.assert_called_once_with()
    engine.dispose.assert_called_once_with()
    checker.assert_called_once_with(engine, 2026, 5)
    output = capsys.readouterr().out
    assert f"READINESS: {'FAIL' if failure else 'PASS'}" in output
    if not failure:
        assert "spread_home_margin_champion_readiness_v1" in output
        assert "Historical elo rows: 2" in output
        assert "2026-10-02T00:00:00+00:00" in output


@pytest.mark.parametrize(
    "flag",
    [
        "--output-dir",
        "--artifact-dir",
        "--model",
        "--fallback",
        "--alpha",
        "--features",
        "--solver",
    ],
)
def test_forbidden_flags(cli, monkeypatch, flag):
    monkeypatch.setattr(sys, "argv", ["run", "--season", "2026", "--week", "5", flag, "x"])
    with pytest.raises(SystemExit):
        cli.parse_args()
