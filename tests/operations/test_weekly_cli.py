import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def cli():
    path = (
        Path(__file__).resolve().parents[2]
        / "scripts/modeling/run_spread_home_margin_weekly_champion.py"
    )
    spec = importlib.util.spec_from_file_location("weekly_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("publish", [False, True])
@pytest.mark.parametrize("code", [0, 1, 2])
def test_cli_lifecycle(cli, monkeypatch, tmp_path, publish, code):
    argv = ["run", "--season", "2026", "--week", "5", "--evidence-dir", str(tmp_path)]
    if publish:
        argv.append("--publish")
    monkeypatch.setattr("sys.argv", argv)
    engine = Mock()
    factory = Mock(return_value=engine)
    runner = Mock(return_value=SimpleNamespace(exit_code=code))
    monkeypatch.setattr(cli, "build_engine", factory)
    monkeypatch.setattr(cli, "run_weekly_champion", runner)
    assert cli.main() == code
    factory.assert_called_once_with()
    engine.dispose.assert_called_once_with()
    runner.assert_called_once_with(
        engine, 2026, 5, publish=publish, confirm=input, evidence_dir=tmp_path
    )


def test_cli_disposes_on_exception(cli, monkeypatch):
    monkeypatch.setattr("sys.argv", ["run", "--season", "2026", "--week", "5"])
    engine = Mock()
    monkeypatch.setattr(cli, "build_engine", Mock(return_value=engine))
    monkeypatch.setattr(cli, "run_weekly_champion", Mock(side_effect=RuntimeError("failed")))
    with pytest.raises(RuntimeError):
        cli.main()
    engine.dispose.assert_called_once()


@pytest.mark.parametrize(
    "flag",
    [
        "--model",
        "--rollback",
        "--fallback",
        "--matrix-version",
        "--alpha",
        "--skip-validation",
        "--skip-readiness",
        "--assume-prior-week-complete",
        "--force",
        "--yes",
        "--pub",
    ],
)
def test_no_bypass_flags(cli, monkeypatch, flag):
    monkeypatch.setattr("sys.argv", ["run", "--season", "2026", "--week", "5", flag])
    with pytest.raises(SystemExit):
        cli.parse_args()
