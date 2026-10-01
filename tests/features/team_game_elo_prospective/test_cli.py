"""CLI contracts with mocked engines; never invoke a live connection."""

import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from nfl_quant.features.team_game_elo_prospective.publisher import PublicationResult


def load_script(name):
    path = Path(__file__).resolve().parents[3] / "scripts/features" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("fail", [False, True])
def test_publish_arguments_summary_disposal(monkeypatch, capsys, fail):
    module = load_script("publish_team_game_elo_prospective")
    engine = MagicMock()
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    publish = MagicMock(
        return_value=PublicationResult((2023, 2024), tuple(range(2018, 2025)), 2, 4, 0)
    )
    if fail:
        publish.side_effect = ValueError("invalid")
    monkeypatch.setattr(module, "publish_elo_prospective", publish)
    monkeypatch.setattr(sys, "argv", ["publish", "--seasons", "2023", "2024", "--batch-size", "7"])
    if fail:
        with pytest.raises(ValueError):
            module.main()
    else:
        module.main()
        output = capsys.readouterr().out
        assert "Feature version: team_game_elo_prospective_v1" in output
        assert "Rows changed: 0" in output and "Team rows: 4" in output
        assert "Requested seasons: [2023, 2024]" in output
        assert "Covered seasons: [2018, 2019, 2020, 2021, 2022, 2023, 2024]" in output
        assert "Target games: 2" in output
    publish.assert_called_once_with(engine, [2023, 2024], batch_size=7)
    engine.dispose.assert_called_once()


@pytest.mark.parametrize("violations", [0, 1])
def test_validate_json_exit_and_disposal(monkeypatch, capsys, violations):
    module = load_script("validate_team_game_elo_prospective")
    engine = MagicMock()
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    report = {"violation_count": violations, "violations": ["bad"] if violations else []}
    validate = MagicMock(return_value=report)
    monkeypatch.setattr(module, "validate_elo_prospective", validate)
    monkeypatch.setattr(sys, "argv", ["validate", "--seasons", "2024"])
    if violations:
        with pytest.raises(SystemExit) as error:
            module.main()
        assert error.value.code == 1
    else:
        module.main()
    assert (
        capsys.readouterr().out
        == json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    validate.assert_called_once_with(engine, [2024])
    engine.dispose.assert_called_once()


def test_validation_exception_disposes(monkeypatch):
    module = load_script("validate_team_game_elo_prospective")
    engine = MagicMock()
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    monkeypatch.setattr(
        module, "validate_elo_prospective", MagicMock(side_effect=RuntimeError("read"))
    )
    monkeypatch.setattr(sys, "argv", ["validate", "--seasons", "2024"])
    with pytest.raises(RuntimeError):
        module.main()
    engine.dispose.assert_called_once()


@pytest.mark.parametrize(
    "name", ["publish_team_game_elo_prospective", "validate_team_game_elo_prospective"]
)
def test_seasons_required_before_engine(monkeypatch, name):
    module = load_script(name)
    engine_factory = MagicMock()
    monkeypatch.setattr(module, "build_engine", engine_factory)
    monkeypatch.setattr(sys, "argv", [name])
    with pytest.raises(SystemExit) as error:
        module.main()
    assert error.value.code == 2
    engine_factory.assert_not_called()


def test_publish_default_batch(monkeypatch):
    module = load_script("publish_team_game_elo_prospective")
    engine = MagicMock()
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    publish = MagicMock(return_value=PublicationResult((2018,), (2018,), 0, 0, 0))
    monkeypatch.setattr(module, "publish_elo_prospective", publish)
    monkeypatch.setattr(sys, "argv", ["publish", "--seasons", "2018"])
    module.main()
    publish.assert_called_once_with(engine, [2018], batch_size=1000)
