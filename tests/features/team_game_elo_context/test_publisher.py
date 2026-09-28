"""Mocked whole-request transactions and CLI behavior; no live connections."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from nfl_quant.features.team_game_elo_context import publisher as p
from nfl_quant.features.team_game_elo_context import validation as v
from tests.features.team_game_elo_context.test_validation import fixture_rows


@pytest.fixture
def orchestration(monkeypatch, game):
    engine = MagicMock()
    conn = engine.connect.return_value.execution_options.return_value.__enter__.return_value
    games = [game(season=2023), game(2, 7, season=2024)]
    # Global chronology is valid; the second game enters the next NFL season.
    coverage = tuple(range(2018, 2025))
    replay = SimpleNamespace(games=games, covered_seasons=coverage)
    rows = fixture_rows(games, [(1500, 1500, 0, 0), (1507.5, 1492.5, 1, 0)])
    events = []
    conn.execute.side_effect = lambda sql: events.append(str(sql))
    load = MagicMock(side_effect=lambda c, s: (events.append("load"), replay)[1])
    build = MagicMock(side_effect=lambda *a, **kw: (events.append("build"), deepcopy(rows))[1])
    actual_validate = v.validate_rows
    validate = MagicMock(
        side_effect=lambda *a, **kw: (events.append("validate"), actual_validate(*a, **kw))[1]
    )
    sync = MagicMock(side_effect=lambda *a, **kw: (events.append("sync"), 4)[1])
    stored = MagicMock(side_effect=lambda *a: (events.append("stored"), deepcopy(rows))[1])
    monkeypatch.setattr(p.repository, "load_replay_inputs", load)
    monkeypatch.setattr(p.repository, "synchronize", sync)
    monkeypatch.setattr(p.repository, "load_stored", stored)
    monkeypatch.setattr(p, "build_rows", build)
    monkeypatch.setattr(p, "validate_rows", validate)
    return SimpleNamespace(**locals())


def test_whole_request_order_counts_and_noop(orchestration):
    o = orchestration
    requested = [2024, 2023, 2024]
    result = p.publish_elo_context(o.engine, requested, batch_size=7)
    assert requested == [2024, 2023, 2024]
    assert o.events == [
        "SELECT pg_advisory_xact_lock(736241908, 1)",
        "load",
        "build",
        "validate",
        "sync",
        "stored",
        "validate",
    ]
    o.engine.connect.assert_called_once()
    o.engine.connect.return_value.execution_options.assert_called_once_with(
        isolation_level="REPEATABLE READ"
    )
    o.conn.begin.assert_called_once()
    assert o.conn.begin.return_value.__exit__.call_args.args[0] is None
    o.load.assert_called_once_with(o.conn, (2023, 2024))
    o.build.assert_called_once_with(o.games, covered_seasons=o.coverage, seasons=(2023, 2024))
    assert o.sync.call_count == 1
    assert o.sync.call_args.args == (o.conn, (2023, 2024), o.rows)
    assert o.sync.call_args.kwargs == {"batch_size": 7}
    assert (result.seasons, result.covered_seasons) == ((2023, 2024), o.coverage)
    assert (result.target_games, result.team_rows, result.rows_changed) == (2, 4, 4)
    o.sync.side_effect = None
    o.sync.return_value = 0
    assert p.publish_elo_context(o.engine, [2023, 2024]).rows_changed == 0


def test_prewrite_failure_prevents_sync(orchestration):
    o = orchestration
    o.build.side_effect = None
    o.build.return_value = [dict(o.rows[0], pregame_elo_rating=999)]
    with pytest.raises(ValueError, match="candidate validation"):
        p.publish_elo_context(o.engine, [2023, 2024])
    o.sync.assert_not_called()
    o.stored.assert_not_called()
    assert o.conn.begin.return_value.__exit__.call_args.args[0] is ValueError


def test_postwrite_failure_rolls_back_whole_request(orchestration):
    o = orchestration
    o.stored.side_effect = None
    o.stored.return_value = o.rows[:2]
    with pytest.raises(ValueError, match="persisted validation"):
        p.publish_elo_context(o.engine, [2023, 2024])
    o.sync.assert_called_once()
    o.conn.begin.assert_called_once()
    assert o.conn.begin.return_value.__exit__.call_args.args[0] is ValueError


def test_write_exception_propagates_and_rolls_back(orchestration):
    o = orchestration
    o.sync.side_effect = RuntimeError("write failure")
    with pytest.raises(RuntimeError, match="write failure"):
        p.publish_elo_context(o.engine, [2023, 2024])
    assert o.conn.begin.return_value.__exit__.call_args.args[0] is RuntimeError
    o.stored.assert_not_called()


def test_read_only_validator_snapshot(orchestration):
    o = orchestration
    report = v.validate_elo_context(o.engine, [2024, 2023])
    assert report["violations"] == []
    assert o.events == ["SET TRANSACTION READ ONLY", "load", "stored"]
    o.engine.connect.assert_called_once()
    o.conn.begin.assert_called_once()
    o.engine.connect.return_value.execution_options.assert_called_once_with(
        isolation_level="REPEATABLE READ"
    )
    o.build.assert_not_called()
    o.sync.assert_not_called()


@pytest.mark.parametrize("seasons,batch", [([], 1), ([True], 1), ([2017], 1), ([2018], 0)])
def test_bad_request_before_connection(seasons, batch):
    engine = MagicMock()
    with pytest.raises(ValueError):
        p.publish_elo_context(engine, seasons, batch_size=batch)
    engine.connect.assert_not_called()


def test_actual_frozen_builder_agrees_with_independent_validator(orchestration, monkeypatch):
    from nfl_quant.features.team_game_elo_context.builder import build_rows

    o = orchestration
    monkeypatch.setattr(p, "build_rows", build_rows)
    result = p.publish_elo_context(o.engine, [2023, 2024])
    assert result.target_games == 2 and result.team_rows == 4


def test_empty_requested_population_still_synchronizes(orchestration):
    o = orchestration
    o.replay.games = []
    o.build.side_effect = None
    o.build.return_value = []
    o.stored.side_effect = None
    o.stored.return_value = []
    o.sync.side_effect = None
    o.sync.return_value = 2
    result = p.publish_elo_context(o.engine, [2023, 2024])
    assert result.target_games == result.team_rows == 0
    assert result.rows_changed == 2
    o.sync.assert_called_once_with(o.conn, (2023, 2024), [], batch_size=1000)
