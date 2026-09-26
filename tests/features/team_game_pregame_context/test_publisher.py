from unittest.mock import MagicMock

import pytest

from nfl_quant.features.team_game_pregame_context import publisher


def install_loaders(monkeypatch, inputs):
    loaders = []
    for name, rows in zip(
        ("load_games", "load_qb", "load_availability", "load_rest", "load_travel", "load_venue"),
        inputs,
        strict=True,
    ):
        loader = MagicMock(return_value=rows)
        monkeypatch.setattr(publisher.repository, name, loader)
        loaders.append(loader)
    return loaders


def test_snapshot_lock_and_counts(inputs, monkeypatch):
    loaders = install_loaders(monkeypatch, inputs)
    sync = MagicMock(return_value=2)
    monkeypatch.setattr(publisher.repository, "synchronize", sync)
    engine = MagicMock()
    connection = engine.connect.return_value.execution_options.return_value.__enter__.return_value
    result = publisher.publish_pregame_context(engine, [2025, 2025], batch_size=12)
    assert (result.seasons, result.target_games, result.team_rows, result.rows_changed) == (
        (2025,),
        1,
        2,
        2,
    )
    engine.connect.return_value.execution_options.assert_called_once_with(
        isolation_level="REPEATABLE READ"
    )
    connection.begin.assert_called_once()
    assert "pg_advisory_xact_lock" in str(connection.execute.call_args.args[0])
    for loader in loaders:
        loader.assert_called_once_with(connection, 2025)
    assert len(sync.call_args.args[2]) == 2
    assert sync.call_args.kwargs == {"batch_size": 12}
    assert connection.begin.return_value.__exit__.call_args.args[0] is None


def test_failed_season_rolls_back_after_prior_commit(season_inputs, monkeypatch):
    inputs_by_season = {season: season_inputs(season) for season in (2024, 2025)}
    loaders = []
    for index, name in enumerate(
        ("load_games", "load_qb", "load_availability", "load_rest", "load_travel", "load_venue")
    ):
        loader = MagicMock(
            side_effect=lambda connection, season, i=index: inputs_by_season[season][i]
        )
        monkeypatch.setattr(publisher.repository, name, loader)
        loaders.append(loader)
    connections = {season: MagicMock() for season in (2024, 2025)}

    def synchronize(connection, season, rows, *, batch_size):
        assert connection is connections[season]
        assert len(rows) == 2 and all(row["season"] == season for row in rows)
        assert all(row["game_id"] == season for row in rows)
        if season == 2025:
            raise ValueError("failed season")
        return 2

    sync = MagicMock(side_effect=synchronize)
    monkeypatch.setattr(publisher.repository, "synchronize", sync)
    engine = MagicMock()
    handles = [MagicMock(), MagicMock()]
    engine.connect.side_effect = handles
    for handle, season in zip(handles, (2024, 2025), strict=True):
        handle.execution_options.return_value.__enter__.return_value = connections[season]
    with pytest.raises(ValueError, match="failed season"):
        publisher.publish_pregame_context(engine, [2024, 2025])
    for season, error in ((2024, None), (2025, ValueError)):
        connection = connections[season]
        connection.begin.assert_called_once()
        assert connection.begin.return_value.__exit__.call_args.args[0] is error
        for loader in loaders:
            loader.assert_any_call(connection, season)
    assert [call.args[1] for call in sync.call_args_list] == [2024, 2025]


def test_cardinality_assertion(inputs, monkeypatch):
    install_loaders(monkeypatch, inputs)
    monkeypatch.setattr(publisher, "build_rows", lambda *args: [])
    sync = MagicMock()
    monkeypatch.setattr(publisher.repository, "synchronize", sync)
    with pytest.raises(ValueError, match="two integrated"):
        publisher.publish_pregame_context(MagicMock(), [2025])
    sync.assert_not_called()
