"""Database-free persistence, provenance, transactions and rerun contracts."""

from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import polars as pl
import pytest

from nfl_quant.features.team_game_availability import publisher, repository
from nfl_quant.features.team_game_availability.builder import build_rows
from nfl_quant.features.team_game_availability.definitions import KEY, PLAYER_KEY
from nfl_quant.ingestion.nflverse import injuries
from nfl_quant.ingestion.nflverse.injury_contract import expected_schema


def test_raw_rerun_retains_first_observation_and_revisions(monkeypatch, corpus):
    store = MagicMock()
    store.lookup.return_value = 100
    monkeypatch.setattr(injuries, "PlayerStore", lambda c: store)
    stored = {}

    def execute(statement, params):
        assert "DO NOTHING" in str(statement) and "DO UPDATE" not in str(statement)
        key = (params["source_partition_season"], params["source_record_hash"])
        inserted = key not in stored
        if inserted:
            stored[key] = deepcopy(params)
        return SimpleNamespace(rowcount=int(inserted))

    connection = SimpleNamespace(execute=execute)
    row = corpus()[1][0]
    assert injuries.insert_records(connection, [row], 1, 1) == 1
    later = dict(row, first_observed_at=row["first_observed_at"] + timedelta(days=1))
    assert injuries.insert_records(connection, [later], 1, 2) == 0
    assert next(iter(stored.values()))["first_observed_at"] == row["first_observed_at"]
    assert injuries.insert_records(connection, corpus(report="Questionable")[1], 1, 3) == 1
    assert len(stored) == 2
    store.create.assert_not_called()
    store.attach.assert_called_with("gsis", row["gsis_id"], 100)


def test_ingestion_reuses_player_creation(monkeypatch, corpus):
    store = MagicMock()
    store.lookup.return_value = None
    store.create.return_value = 321
    monkeypatch.setattr(injuries, "PlayerStore", lambda c: store)
    connection = MagicMock()
    connection.execute.return_value.rowcount = 1
    injuries.insert_records(connection, corpus()[1], 1, 1)
    store.create.assert_called_once()
    assert store.lookup.call_args.args[0] == "gsis"
    assert all(c.args[0] == "gsis" for c in store.attach.call_args_list)


def test_ingestion_loads_partitions_and_tracks_runs(monkeypatch, corpus):
    loads = []

    def load(seasons):
        loads.append(seasons)
        season = seasons[0]
        row = corpus(season)[1][0]
        schema = expected_schema(season)
        return pl.DataFrame([{k: row[k] for k in schema}], schema=schema)

    monkeypatch.setattr(injuries.nfl, "load_injuries", load)
    for name, value in (
        ("ensure_nflverse_source", 1),
        ("create_ingestion_run", 2),
        ("insert_records", 1),
        ("mark_ingestion_succeeded", None),
        ("mark_ingestion_failed", None),
    ):
        monkeypatch.setattr(injuries, name, MagicMock(return_value=value))
    result = injuries.ingest_injuries(MagicMock(), [2024, 2025], batch_size=1)
    assert loads == [[2024], [2025]]
    assert result.records_extracted == result.records_inserted == 2
    injuries.mark_ingestion_succeeded.assert_called_once()
    injuries.mark_ingestion_failed.assert_not_called()


def test_ingestion_failure_marks_run(monkeypatch):
    monkeypatch.setattr(injuries, "ensure_nflverse_source", MagicMock(return_value=1))
    monkeypatch.setattr(injuries, "create_ingestion_run", MagicMock(return_value=2))
    monkeypatch.setattr(injuries, "mark_ingestion_failed", MagicMock())
    monkeypatch.setattr(injuries.nfl, "load_injuries", MagicMock(side_effect=ValueError("drift")))
    with pytest.raises(ValueError, match="drift"):
        injuries.ingest_injuries(MagicMock(), [2024])
    injuries.mark_ingestion_failed.assert_called_once()


def test_ingestion_locks_before_source_observation(monkeypatch, corpus):
    engine = MagicMock()
    connection = engine.begin.return_value.__enter__.return_value
    events = []
    connection.execute.side_effect = lambda *args: events.append(str(args[0]))

    def load(seasons):
        assert any("pg_advisory_xact_lock(736241903" in event for event in events)
        row = corpus()[1][0]
        schema = expected_schema(2024)
        return pl.DataFrame([{k: row[k] for k in schema}], schema=schema)

    monkeypatch.setattr(injuries.nfl, "load_injuries", load)
    for name, value in (
        ("ensure_nflverse_source", 1),
        ("create_ingestion_run", 2),
        ("insert_records", 1),
        ("mark_ingestion_succeeded", None),
    ):
        monkeypatch.setattr(injuries, name, MagicMock(return_value=value))
    injuries.ingest_injuries(engine, [2024])
    assert injuries.insert_records.call_count == 1


def test_upsert_null_safe_clock_guards(corpus):
    players, teams = build_rows(*corpus())
    for table, row, key in (
        ("player_game_availability", players[0], PLAYER_KEY),
        ("team_game_availability", teams[0], KEY),
    ):
        sql = str(repository.upsert_sql(table, tuple(row), key))
        assert "updated_at = CURRENT_TIMESTAMP WHERE" in sql
        for field in row:
            if field not in key:
                assert f"{table}.{field} IS DISTINCT FROM EXCLUDED.{field}" in sql
        assert "created_at =" not in sql


def test_synchronize_removes_stale_player_and_retains_missing_teams(monkeypatch, corpus):
    players, teams = build_rows(*corpus())
    monkeypatch.setattr(repository, "load_stored", lambda c, s: (players, teams))
    connection = MagicMock()
    connection.execute.return_value.rowcount = 1
    repository.synchronize(connection, 2024, [], teams, batch_size=1)
    calls = connection.execute.call_args_list
    assert "DELETE FROM features.player_game_availability" in str(calls[0].args[0])
    assert len(calls) == 3
    assert not any("DELETE FROM features.team" in str(c.args[0]) for c in calls)


def test_publisher_repeatable_read_noop_and_season_rollback(monkeypatch, corpus):
    monkeypatch.setattr(publisher, "load_inputs", lambda c, s: corpus(s))
    monkeypatch.setattr(publisher, "synchronize", MagicMock(return_value=0))
    engine = MagicMock()
    result = publisher.publish_availability(engine, [2024], batch_size=1)
    assert (result.target_games, result.player_rows, result.team_rows, result.rows_changed) == (
        1,
        1,
        2,
        0,
    )
    engine.connect.return_value.execution_options.assert_called_with(
        isolation_level="REPEATABLE READ"
    )
    connection = engine.connect.return_value.execution_options.return_value.__enter__.return_value
    assert connection.begin.call_count == 1
    assert connection.begin.return_value.__exit__.call_args.args[0] is None
    monkeypatch.setattr(publisher, "load_inputs", lambda c, s: corpus(s, observed=1))
    with pytest.raises(ValueError, match="pre-kickoff observation"):
        publisher.publish_availability(engine, [2025])
    assert connection.begin.return_value.__exit__.call_args.args[0] is ValueError
    assert publisher.synchronize.call_count == 1


def test_empty_partition_retains_unknown_population_and_invalid_options(monkeypatch, corpus):
    inputs = list(corpus())
    inputs[1] = []
    monkeypatch.setattr(publisher, "load_inputs", lambda c, s: inputs)
    persist = MagicMock(return_value=2)
    monkeypatch.setattr(publisher, "synchronize", persist)
    result = publisher.publish_availability(MagicMock(), [2024])
    assert result.player_rows == 0 and result.team_rows == 2
    assert all(r["coverage_status"] == "missing_source" for r in persist.call_args.args[3])
    with pytest.raises(ValueError, match="batch_size"):
        publisher.publish_availability(MagicMock(), [2024], batch_size=0)
