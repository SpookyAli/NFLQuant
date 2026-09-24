from unittest.mock import MagicMock

import pytest
from sqlalchemy.dialects import postgresql

from nfl_quant.features.team_game_pregame_context import repository as repo
from nfl_quant.features.team_game_pregame_context.builder import build_rows
from nfl_quant.features.team_game_pregame_context.definitions import FIELDS, KEY


@pytest.mark.parametrize(
    "loader,table,version",
    [
        (repo.load_qb, "team_game_qb_context", "qb_starter_context_v1"),
        (repo.load_availability, "team_game_availability", "team_game_availability_v1"),
        (repo.load_rest, "team_game_rest_context", "team_game_rest_context_v1"),
        (repo.load_travel, "team_game_travel_context", "team_game_travel_context_v1"),
        (repo.load_venue, "game_venue_context", "game_venue_context_v1"),
    ],
)
def test_exact_source_loaders(loader, table, version):
    connection = MagicMock()
    connection.execute.return_value.mappings.return_value = [{"game_id": 1}]
    assert loader(connection, 2025) == [{"game_id": 1}]
    sql, params = connection.execute.call_args.args
    assert f"features.{table}" in str(sql)
    assert "JOIN core.game" in str(sql) and "g.season = :season" in str(sql)
    assert params == {"season": 2025, "version": version}


def test_target_predicate():
    sql = str(repo.LOAD_GAMES_SQL)
    for fragment in (
        "season = :season",
        "'final', 'scheduled'",
        "kickoff_at IS NOT NULL",
        "home_team_id IS NOT NULL",
        "away_team_id IS NOT NULL",
        "home_team_id <> away_team_id",
    ):
        assert fragment in sql


@pytest.mark.parametrize("rowcount", [0, 1])
def test_sync_propagates_reported_rowcount(inputs, monkeypatch, rowcount):
    # This verifies propagation only, not PostgreSQL execution or timestamp behavior.
    rows = build_rows(*inputs)[:1]
    monkeypatch.setattr(repo, "load_stored", lambda *args: rows)
    connection = MagicMock()
    connection.execute.return_value.rowcount = rowcount
    assert repo.synchronize(connection, 2025, rows, batch_size=100000) == rowcount
    for call in connection.execute.call_args_list:
        sql, params = call.args
        assert len(params) == len(FIELDS) < 60000
        assert "IS DISTINCT FROM" in str(sql)
        assert "updated_at = CURRENT_TIMESTAMP WHERE" in str(sql)
        assert "created_at =" not in str(sql)


def test_compiled_upsert_guards_every_mutable_field_and_update_clock():
    sql = str(repo.UPSERT_SQL.compile(dialect=postgresql.dialect()))
    insert, update = sql.split("DO UPDATE SET ")
    assignments, guard = update.split(" WHERE ")
    mutable = set(FIELDS) - set(KEY)
    assert set(assignments.split(", ")) == {
        *(f"{field} = EXCLUDED.{field}" for field in mutable),
        "updated_at = CURRENT_TIMESTAMP",
    }
    assert set(guard.split(" OR ")) == {
        f"team_game_pregame_context.{field} IS DISTINCT FROM EXCLUDED.{field}" for field in mutable
    }
    for field in KEY:
        assert f"{field} = EXCLUDED.{field}" not in assignments.split(", ")
        assert f"team_game_pregame_context.{field} IS DISTINCT FROM" not in guard
    assert "ON CONFLICT (game_id, team_id, feature_version)" in insert
    assert "created_at" not in sql
    assert "updated_at" not in insert and "updated_at" not in guard
    assert sql.count("CURRENT_TIMESTAMP") == sql.count("updated_at") == 1


def test_stale_deletion_and_duplicate_rejection(inputs, monkeypatch):
    rows = build_rows(*inputs)
    monkeypatch.setattr(repo, "load_stored", lambda *args: rows)
    connection = MagicMock()
    connection.execute.return_value.rowcount = 1
    assert repo.synchronize(connection, 2025, rows[:1]) == 2
    assert connection.execute.call_args_list[0].args[0] is repo.DELETE_SQL
    assert connection.execute.call_args_list[0].args[1]["team_id"] == 20
    connection.reset_mock()
    with pytest.raises(ValueError, match="Duplicate"):
        repo.synchronize(connection, 2025, rows + rows)
    connection.execute.assert_not_called()


@pytest.mark.parametrize("size", [0, -1, True, 1.5])
def test_invalid_batch_size(size):
    with pytest.raises(ValueError):
        repo.synchronize(MagicMock(), 2025, [], batch_size=size)


def test_season_version_guard(inputs):
    rows = build_rows(*inputs)
    with pytest.raises(ValueError):
        repo.synchronize(MagicMock(), 2024, rows)
    rows[0]["feature_version"] = "wrong"
    with pytest.raises(ValueError):
        repo.synchronize(MagicMock(), 2025, rows)
