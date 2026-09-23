"""Season transactions, bounded output batches, failure cleanup, and CLI."""

import importlib.util
from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from nfl_quant.features.team_game_pbp import publisher
from nfl_quant.features.team_game_pbp.definitions import TEAM_GAME_PBP_FEATURE_VERSION


@pytest.mark.parametrize(
    "seasons, batch_size", [([], 500), ([2018], 0), ([2018], -1), ([2018], True), ([2018], 1.5)]
)
def test_publisher_rejects_invalid_input(seasons, batch_size):
    engine = MagicMock()
    with pytest.raises(ValueError):
        publisher.publish_team_game_pbp_features(engine, seasons, batch_size)
    engine.connect.assert_not_called()


def test_season_transactions_and_batches(monkeypatch, event_factory):
    engine = MagicMock()
    seasons_seen = []
    closed = []

    def games(connection, *, season, batch_size):
        seasons_seen.append(season)
        assert batch_size == 3
        try:
            for game_id in (10, 20):
                yield [event_factory(game_id=game_id, season=season)]
        finally:
            closed.append(season)

    monkeypatch.setattr(publisher, "iter_game_events", games)
    upsert = MagicMock(side_effect=lambda connection, rows: len(rows))
    monkeypatch.setattr(publisher, "upsert_feature_rows", upsert)
    result = publisher.publish_team_game_pbp_features(engine, [2019, 2018, 2018], 3)
    assert result == publisher.TeamGamePbpPublicationResult(TEAM_GAME_PBP_FEATURE_VERSION, 4, 8, 8)
    assert seasons_seen == closed == [2018, 2019]
    assert [len(call.args[1]) for call in upsert.call_args_list] == [3, 1, 3, 1]
    assert engine.connect.call_count == 2
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.assert_called_with(isolation_level="REPEATABLE READ")
    assert connection.execution_options.return_value.begin.call_count == 2
    with pytest.raises(FrozenInstanceError):
        result.rows_changed = 0


def test_unchanged_and_empty_publication(monkeypatch, event_factory):
    monkeypatch.setattr(
        publisher, "iter_game_events", lambda *a, **k: (e for e in [[event_factory()]])
    )
    upsert = MagicMock(return_value=0)
    monkeypatch.setattr(publisher, "upsert_feature_rows", upsert)
    result = publisher.publish_team_game_pbp_features(MagicMock(), [2018])
    assert (result.games_processed, result.feature_rows, result.rows_changed) == (1, 2, 0)
    monkeypatch.setattr(publisher, "iter_game_events", lambda *a, **k: (e for e in []))
    upsert.reset_mock()
    result = publisher.publish_team_game_pbp_features(MagicMock(), [2018])
    assert (result.games_processed, result.feature_rows, result.rows_changed) == (0, 0, 0)
    upsert.assert_not_called()


def test_failure_rolls_back_season_and_closes_stream(monkeypatch, event_factory):
    closed = []

    def games(*args, **kwargs):
        try:
            yield [event_factory()]
            yield [event_factory(game_id=20, possession_team_id=999)]
        finally:
            closed.append(True)

    monkeypatch.setattr(publisher, "iter_game_events", games)
    upsert = MagicMock(return_value=2)
    monkeypatch.setattr(publisher, "upsert_feature_rows", upsert)
    engine = MagicMock()
    with pytest.raises(ValueError, match="participant"):
        publisher.publish_team_game_pbp_features(engine, [2018, 2019], 2)
    assert closed == [True]
    upsert.assert_called_once()
    engine.connect.assert_called_once()
    connection = engine.connect.return_value.__enter__.return_value.execution_options.return_value
    assert connection.begin.return_value.__exit__.call_args.args[0] is ValueError


def test_cli_defaults_and_output(monkeypatch, capsys):
    path = (
        Path(__file__).resolve().parents[3]
        / "scripts"
        / "features"
        / "publish_team_game_pbp_features.py"
    )
    spec = importlib.util.spec_from_file_location("team_pbp_cli", path)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.setattr("sys.argv", [str(path)])
    assert vars(cli.parse_args()) == {"seasons": [2018], "batch_size": 500}
    engine = MagicMock()
    monkeypatch.setattr(cli, "build_engine", lambda: engine)
    publish = MagicMock(
        return_value=publisher.TeamGamePbpPublicationResult(TEAM_GAME_PBP_FEATURE_VERSION, 1, 2, 0)
    )
    monkeypatch.setattr(cli, "publish_team_game_pbp_features", publish)
    cli.main()
    publish.assert_called_once_with(engine, [2018], 500)
    engine.dispose.assert_called_once()
    assert "Rows changed:       0" in capsys.readouterr().out
