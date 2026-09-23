"""Season atomicity, bounded persistence, two perspectives, and no-op harness."""

import importlib.util
from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from nfl_quant.features.team_game_pbp.definitions import TEAM_GAME_PBP_FEATURE_VERSION
from nfl_quant.features.team_game_pregame_pbp import publisher
from nfl_quant.features.team_game_pregame_pbp.definitions import (
    TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
)


@pytest.mark.parametrize(
    "seasons, size",
    [([], 500), ([2018], 0), ([2018], -1), ([2018], True), ([2018], 1.5), ([2018], "500")],
)
def test_invalid_publication_arguments(seasons, size):
    engine = MagicMock()
    with pytest.raises(ValueError):
        publisher.publish_team_game_pregame_pbp_features(engine, seasons, size)
    engine.connect.assert_not_called()


def test_publisher_counts_batches_and_repeated_noop(monkeypatch, source_factory, target_factory):
    targets = MagicMock(
        side_effect=lambda connection, season: [
            target_factory(100 + season, season=season),
            target_factory(200 + season, season=season),
        ]
    )
    history = MagicMock(return_value=[source_factory()])
    monkeypatch.setattr(publisher, "load_target_games", targets)
    monkeypatch.setattr(publisher, "load_history", history)
    stored = {}
    batch_sizes = []

    def persist(connection, rows):
        batch_sizes.append(len(rows))
        changed = 0
        for row in rows:
            key = (row["game_id"], row["team_id"], row["feature_version"])
            if stored.get(key) != row:
                changed += 1
                stored[key] = dict(row)
        return changed

    monkeypatch.setattr(publisher, "upsert_pregame_rows", persist)
    engine = MagicMock()
    first = publisher.publish_team_game_pregame_pbp_features(engine, [2019, 2018, 2018], 3)
    assert (first.target_games, first.feature_rows, first.rows_changed) == (4, 8, 8)
    assert batch_sizes == [3, 1, 3, 1]
    assert [call.kwargs["season"] for call in targets.call_args_list] == [2018, 2019]
    assert history.call_count == 2
    assert history.call_args.kwargs["team_ids"] == [1, 2]
    second = publisher.publish_team_game_pregame_pbp_features(engine, [2018, 2019], 3)
    assert (second.target_games, second.feature_rows, second.rows_changed) == (4, 8, 0)
    assert len(stored) == 8
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.assert_called_with(isolation_level="REPEATABLE READ")
    assert connection.execution_options.return_value.begin.call_count == 4
    with pytest.raises(FrozenInstanceError):
        first.rows_changed = 0


def test_empty_season_avoids_history_query(monkeypatch):
    monkeypatch.setattr(publisher, "load_target_games", MagicMock(return_value=[]))
    history = MagicMock()
    persist = MagicMock()
    monkeypatch.setattr(publisher, "load_history", history)
    monkeypatch.setattr(publisher, "upsert_pregame_rows", persist)
    result = publisher.publish_team_game_pregame_pbp_features(MagicMock(), [2018])
    assert (result.target_games, result.feature_rows, result.rows_changed) == (0, 0, 0)
    history.assert_not_called()
    persist.assert_not_called()


def test_failure_rolls_back_later_season(monkeypatch, target_factory):
    monkeypatch.setattr(
        publisher,
        "load_target_games",
        MagicMock(
            side_effect=[
                [target_factory()],
                [target_factory(200), target_factory(201, away_team_id=1)],
            ]
        ),
    )
    monkeypatch.setattr(publisher, "load_history", MagicMock(return_value=[]))
    persist = MagicMock(return_value=2)
    monkeypatch.setattr(publisher, "upsert_pregame_rows", persist)
    engine = MagicMock()
    with pytest.raises(ValueError, match="Invalid target"):
        publisher.publish_team_game_pregame_pbp_features(engine, [2018, 2019, 2020], 2)
    assert persist.call_count == 2
    assert engine.connect.call_count == 2
    connection = engine.connect.return_value.__enter__.return_value.execution_options.return_value
    exits = connection.begin.return_value.__exit__.call_args_list
    assert exits[0].args[0] is None
    assert exits[1].args[0] is ValueError


def test_pregame_cli(monkeypatch, capsys):
    path = (
        Path(__file__).resolve().parents[3]
        / "scripts"
        / "features"
        / "publish_team_game_pregame_pbp_features.py"
    )
    spec = importlib.util.spec_from_file_location("pregame_cli", path)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.setattr("sys.argv", [str(path)])
    assert vars(cli.parse_args()) == {"seasons": [2018], "batch_size": 500}
    engine = MagicMock()
    monkeypatch.setattr(cli, "build_engine", lambda: engine)
    publish = MagicMock(
        return_value=publisher.TeamGamePregamePbpPublicationResult(
            TEAM_GAME_PREGAME_PBP_FEATURE_VERSION, TEAM_GAME_PBP_FEATURE_VERSION, 1, 2, 0
        )
    )
    monkeypatch.setattr(cli, "publish_team_game_pregame_pbp_features", publish)
    cli.main()
    publish.assert_called_once_with(engine, [2018], 500)
    engine.dispose.assert_called_once()
    assert "Rows changed:           0" in capsys.readouterr().out
