"""Offline SQL, season transactions, read-only validation, and no-op semantics."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from nfl_quant.features.team_game_rest_context import publisher, repository, validation
from nfl_quant.features.team_game_rest_context.builder import build_rows
from nfl_quant.features.team_game_rest_context.definitions import FIELDS, KEY


def test_upsert_guards_every_semantic_field_and_never_created_at():
    sql = str(repository.UPSERT_SQL)
    assert "updated_at = CURRENT_TIMESTAMP WHERE" in sql
    assert "created_at" not in sql
    for field in FIELDS:
        if field not in KEY:
            assert f"team_game_rest_context.{field} IS DISTINCT FROM EXCLUDED.{field}" in sql


def test_noop_preserves_clocks_and_stale_rows_removed(monkeypatch, game_factory):
    rows = build_rows([game_factory(1), game_factory(2, 7)])
    stored = {}

    def execute(sql, params):
        key = tuple(params[k] for k in KEY)
        if "DELETE" in str(sql):
            del stored[key]
            return SimpleNamespace(rowcount=1)
        old = stored.get(key)
        changed = old is None or any(old[k] != params[k] for k in FIELDS)
        if changed:
            stored[key] = dict(
                params, created_at=old["created_at"] if old else "created", updated_at="updated"
            )
        return SimpleNamespace(rowcount=int(changed))

    monkeypatch.setattr(repository, "load_stored", lambda c, s: list(stored.values()))
    conn = SimpleNamespace(execute=execute)
    assert repository.synchronize(conn, 2024, rows, batch_size=1) == 4
    before = deepcopy(stored)
    assert repository.synchronize(conn, 2024, rows, batch_size=2) == 0
    assert stored == before
    assert repository.synchronize(conn, 2024, rows[:2], batch_size=1) == 2
    assert len(stored) == 2


def test_duplicate_outputs_and_invalid_batch_fail_before_db(game_factory):
    conn = MagicMock()
    rows = build_rows([game_factory()])
    with pytest.raises(ValueError, match="Duplicate"):
        repository.synchronize(conn, 2024, rows + [rows[0]])
    for batch in (0, -1, True, 1.5):
        with pytest.raises(ValueError, match="batch_size"):
            publisher.publish_rest_context(MagicMock(), [2024], batch_size=batch)
    conn.execute.assert_not_called()


def test_atomic_seasons_prior_success_survives_later_failure(monkeypatch, game_factory):
    engine = MagicMock()
    connection = engine.connect.return_value.execution_options.return_value.__enter__.return_value
    valid = [game_factory(1)]
    invalid = [
        game_factory(2, season=2025, game_status="scheduled"),
        game_factory(3, 7, season=2025),
    ]
    monkeypatch.setattr(publisher, "load_games", MagicMock(side_effect=[valid, invalid]))
    persist = MagicMock(return_value=2)
    monkeypatch.setattr(publisher, "synchronize", persist)
    with pytest.raises(ValueError, match="not final"):
        publisher.publish_rest_context(engine, [2024, 2025])
    assert persist.call_count == 1
    exits = connection.begin.return_value.__exit__.call_args_list
    assert exits[0].args[0] is None and exits[1].args[0] is ValueError
    assert "pg_advisory_xact_lock" in str(connection.execute.call_args.args[0])
    engine.connect.return_value.execution_options.assert_called_with(
        isolation_level="REPEATABLE READ"
    )


def test_publication_summary_and_empty_population_cleanup(monkeypatch, game_factory):
    monkeypatch.setattr(publisher, "load_games", lambda c, s: [game_factory()])
    persist = MagicMock(return_value=0)
    monkeypatch.setattr(publisher, "synchronize", persist)
    result = publisher.publish_rest_context(MagicMock(), [2024])
    assert (result.target_games, result.team_rows, result.rows_changed) == (1, 2, 0)
    monkeypatch.setattr(publisher, "load_games", lambda c, s: [])
    publisher.publish_rest_context(MagicMock(), [2024])
    assert persist.call_args.args[2] == []


def test_validation_readonly_snapshot(monkeypatch, game_factory):
    engine = MagicMock()
    conn = engine.connect.return_value.execution_options.return_value.__enter__.return_value
    games = [game_factory()]
    monkeypatch.setattr(validation, "load_games", lambda c, s: games)
    monkeypatch.setattr(validation, "load_stored", lambda c, s: build_rows(games))
    reports = validation.validate_rest_context(engine, [2024])
    assert reports["2024"]["violations"] == []
    assert str(conn.execute.call_args.args[0]) == "SET TRANSACTION READ ONLY"
    engine.connect.return_value.execution_options.assert_called_once_with(
        isolation_level="REPEATABLE READ"
    )


def test_repository_keeps_nonfinal_history_and_stale_seasons():
    sql = str(repository.LOAD_GAMES_SQL)
    assert "game_status IN" not in sql
    assert "core.game" in sql and "game_result" not in sql
    assert "updated_at" not in sql
    assert "f.season = :season OR g.season = :season" in str(repository.LOAD_STORED_SQL)
    assert "feature_version = :version" in str(repository.LOAD_STORED_SQL)
