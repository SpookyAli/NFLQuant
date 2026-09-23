"""Publication and read-only validation command contracts."""

import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from nfl_quant.models.game_feature_matrix.builder import build_matrix_row
from nfl_quant.models.game_feature_matrix.publisher import GameModelMatrixPublicationResult


def load_script(name):
    path = Path(__file__).resolve().parents[3] / "scripts" / "modeling" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_matrix_publisher_cli(monkeypatch, capsys):
    cli = load_script("publish_game_model_matrix")
    monkeypatch.setattr("sys.argv", ["publish_game_model_matrix.py"])
    assert vars(cli.parse_args()) == {"seasons": [2018], "batch_size": 500}
    engine = MagicMock()
    monkeypatch.setattr(cli, "build_engine", lambda: engine)
    publish = MagicMock(
        return_value=GameModelMatrixPublicationResult("matrix", "source", 2, 2, 1, 1, 0)
    )
    monkeypatch.setattr(cli, "publish_game_model_matrix", publish)
    cli.main()
    publish.assert_called_once_with(engine, [2018], 500)
    engine.dispose.assert_called_once()
    assert "Rows changed:           0" in capsys.readouterr().out


@pytest.mark.parametrize("corrupt", [False, True])
def test_matrix_validator_cli(monkeypatch, capsys, matrix_source_factory, corrupt):
    cli = load_script("validate_game_model_matrix")
    monkeypatch.setattr("sys.argv", ["validate_game_model_matrix.py", "--seasons", "2018"])
    engine = MagicMock()
    monkeypatch.setattr(cli, "build_engine", lambda: engine)
    source = matrix_source_factory()
    row = build_matrix_row(**source)
    row["updated_at"] = source["home"]["updated_at"]
    if corrupt:
        row["target_total_points"] = -1
    monkeypatch.setattr(cli, "load_matrix_sources", lambda *a, **k: [source])
    monkeypatch.setattr(cli, "load_stored_matrix", lambda *a, **k: [row])
    if corrupt:
        with pytest.raises(SystemExit) as exc:
            cli.main()
        assert exc.value.code == 1
    else:
        cli.main()
    connection = engine.connect.return_value.__enter__.return_value.execution_options.return_value
    assert str(connection.execute.call_args.args[0]) == "SET TRANSACTION READ ONLY"
    engine.dispose.assert_called_once()
    output = capsys.readouterr().out
    assert "Matrix rows: 1" in output
    if not corrupt:
        assert "0 invariant violations" in output
