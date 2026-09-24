import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from nfl_quant.features.team_game_pregame_context.publisher import PublicationResult


def cli(name):
    path = Path(__file__).resolve().parents[3] / "scripts" / "features" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_publisher_cli(monkeypatch, capsys):
    module = cli("publish_team_game_pregame_context")
    monkeypatch.setattr("sys.argv", ["publish"])
    assert vars(module.parse_args()) == {"seasons": [2018], "batch_size": 1000}
    engine = MagicMock()
    publish = MagicMock(return_value=PublicationResult((2025,), 1, 2, 0))
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    monkeypatch.setattr(module, "publish_pregame_context", publish)
    monkeypatch.setattr("sys.argv", ["publish", "--seasons", "2025", "--batch-size", "12"])
    module.main()
    publish.assert_called_once_with(engine, [2025], batch_size=12)
    engine.dispose.assert_called_once()
    assert "Rows changed: 0" in capsys.readouterr().out


@pytest.mark.parametrize("violations", [0, 1])
def test_validator_cli(monkeypatch, capsys, violations):
    module = cli("validate_team_game_pregame_context")
    monkeypatch.setattr("sys.argv", ["validate"])
    assert vars(module.parse_args()) == {"seasons": [2018]}
    engine = MagicMock()
    validate = MagicMock(return_value={"violation_count": violations})
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    monkeypatch.setattr(module, "validate_pregame_context", validate)
    monkeypatch.setattr("sys.argv", ["validate", "--seasons", "2024", "2025"])
    if violations:
        with pytest.raises(SystemExit) as exc:
            module.main()
        assert exc.value.code == 1
    else:
        module.main()
    validate.assert_called_once_with(engine, [2024, 2025])
    engine.dispose.assert_called_once()
    assert "violation_count" in capsys.readouterr().out


@pytest.mark.parametrize(
    "name,action",
    [
        ("publish_team_game_pregame_context", "publish_pregame_context"),
        ("validate_team_game_pregame_context", "validate_pregame_context"),
    ],
)
def test_dispose_on_failure(monkeypatch, name, action):
    module = cli(name)
    engine = MagicMock()
    monkeypatch.setattr("sys.argv", [name])
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    monkeypatch.setattr(module, action, MagicMock(side_effect=ValueError("failure")))
    with pytest.raises(ValueError):
        module.main()
    engine.dispose.assert_called_once()
