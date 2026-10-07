"""Read-only validation CLI and independent SQL cutoff contract."""

import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy import text

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts" / "features"


def test_independent_history_validation_sql():
    from importlib.resources import files

    sql = (
        files("nfl_quant.features.team_game_pregame_pbp")
        .joinpath("validation.sql")
        .read_text(encoding="utf-8")
    )
    assert "h.kickoff_at < t.kickoff_at" in sql
    assert "h.game_id <> t.game_id" in sql
    assert "h.kickoff_at <= t.kickoff_at" not in sql
    assert "recent_rank <= 5 OR season = target_season" in sql
    assert "FULL OUTER JOIN stored" in sql
    assert "sha256(convert_to" in sql
    assert "raw." not in sql and "core.play_event" not in sql
    assert set(text(sql).compile().params) == {
        "season",
        "feature_version",
        "source_feature_version",
    }


@pytest.mark.parametrize("violations", [[], [{"game_id": 10, "violation": "missing target"}]])
def test_readonly_validation_cli(monkeypatch, capsys, violations):
    path = SCRIPTS / "validate_team_game_pregame_pbp_features.py"
    spec = importlib.util.spec_from_file_location("pregame_validation_cli", path)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.setattr("sys.argv", [str(path), "--seasons", "2018"])
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value.execution_options.return_value
    result = connection.execute.return_value.mappings.return_value
    result.all.return_value = violations
    result.one.return_value = {"feature_rows": 2, "max_updated_at": "unchanged"}
    monkeypatch.setattr(cli, "build_engine", lambda: engine)
    if violations:
        with pytest.raises(SystemExit) as exc:
            cli.main()
        assert exc.value.code == 1
    else:
        cli.main()
    assert str(connection.execute.call_args_list[0].args[0]) == "SET TRANSACTION READ ONLY"
    assert connection.execute.call_count == 3
    engine.dispose.assert_called_once()
    output = capsys.readouterr().out
    assert f"{len(violations)} invariant violations" in output
    assert "MAX(updated_at): unchanged" in output
