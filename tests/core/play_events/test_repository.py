"""Exercise SQL generation and version ranking without a PostgreSQL service."""

from unittest.mock import MagicMock

from sqlalchemy import create_engine, text

from nfl_quant.core.play_events.repository import (
    EVENT_FIELDS,
    MAX_BATCH_SIZE,
    RAW_FIELDS,
    SYNC_EXTERNAL_IDS_SQL,
    iter_latest_raw_play_batches,
    sync_external_ids,
    upsert_play_events,
)


def test_latest_versions_and_season_correction():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS raw")
        definitions = ", ".join(f"{name}" for name in RAW_FIELDS)
        connection.exec_driver_sql(
            f"CREATE TABLE raw.nflverse_pbp ({definitions}, ingested_at, raw_payload)"
        )
        insert = text("""
            INSERT INTO raw.nflverse_pbp (
                raw_pbp_id, source_id, source_game_id, source_play_id, season,
                observed_at, ingested_at, raw_payload
            ) VALUES (:id, :source, 'game', :play, :season, :observed, :ingested, '{}')
        """)
        rows = [
            # Observation, ingestion, and raw ID each independently break ties.
            (1, 1, 10, 2018, 1, 9),
            (2, 1, 10, 2018, 2, 1),
            (3, 1, 20, 2018, 2, 1),
            (4, 1, 20, 2018, 2, 2),
            (5, 1, 30, 2018, 2, 2),
            (6, 1, 30, 2018, 2, 2),
            (7, 1, 40, 2018, 1, 1),
            (8, 1, 40, 2019, 2, 2),
            (9, 2, 10, 2018, 3, 3),
        ]
        connection.execute(
            insert,
            [
                dict(
                    zip(
                        ("id", "source", "play", "season", "observed", "ingested"), row, strict=True
                    )
                )
                for row in rows
            ],
        )
        batches = list(
            iter_latest_raw_play_batches(connection, source_id=1, season=2018, batch_size=2)
        )
        assert [len(batch) for batch in batches] == [2, 1]
        assert [row["raw_pbp_id"] for batch in batches for row in batch] == [2, 4, 6]
        assert all("raw_payload" not in row for batch in batches for row in batch)
    engine.dispose()


def test_multirow_upsert_and_hash_guard():
    connection = MagicMock()
    connection.execute.return_value.rowcount = 1
    record = dict.fromkeys(EVENT_FIELDS)
    assert upsert_play_events(connection, [record, record]) == 1
    connection.execute.assert_called_once()
    statement, parameters = connection.execute.call_args.args
    sql = str(statement)
    assert "ON CONFLICT (game_id, event_sequence)" in sql
    assert "updated_at = CURRENT_TIMESTAMP" in sql
    assert "source_record_hash IS DISTINCT FROM EXCLUDED.source_record_hash" in sql
    assert len(parameters) == 2 * len(EVENT_FIELDS)
    assert ":game_id_0" in sql and ":game_id_1" in sql
    connection.execute.return_value.rowcount = 0
    assert upsert_play_events(connection, [record]) == 0


def test_large_batch_respects_parameter_limit():
    connection = MagicMock()
    connection.execute.return_value.rowcount = 0
    upsert_play_events(connection, [dict.fromkeys(EVENT_FIELDS)] * (MAX_BATCH_SIZE + 1))
    assert connection.execute.call_count == 2
    for call in connection.execute.call_args_list:
        assert len(call.args[1]) <= 60000


def test_empty_batch():
    connection = MagicMock()
    assert upsert_play_events(connection, []) == 0
    connection.execute.assert_not_called()


def test_upsert_rerun_preserves_count_and_timestamp():
    """Execute the portable ON CONFLICT subset against an in-memory database."""

    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS core")
        definitions = ", ".join(EVENT_FIELDS)
        connection.exec_driver_sql(
            f"CREATE TABLE core.play_event ({definitions}, "
            "updated_at DEFAULT 'original', UNIQUE (game_id, event_sequence))"
        )
        record = dict.fromkeys(EVENT_FIELDS)
        record.update(game_id=1, event_sequence=10, source_record_hash="a", description="old")
        assert upsert_play_events(connection, [record]) == 1
        assert upsert_play_events(connection, [record]) == 0
        assert connection.exec_driver_sql(
            "SELECT updated_at FROM core.play_event"
        ).scalar_one() == "original"
        record.update(source_record_hash="b", description="corrected", ingestion_run_id=20)
        assert upsert_play_events(connection, [record]) == 1
        row = connection.exec_driver_sql("SELECT * FROM core.play_event").mappings().one()
        assert row["description"] == "corrected"
        assert row["ingestion_run_id"] == 20
        assert row["updated_at"] != "original"
        assert upsert_play_events(connection, [record]) == 0
        assert connection.exec_driver_sql("SELECT COUNT(*) FROM core.play_event").scalar_one() == 1
    engine.dispose()


def test_external_identity_sync_is_set_based_and_guarded():
    connection = MagicMock()
    connection.execute.return_value.rowcount = 0
    assert sync_external_ids(connection, source_id=1, season=2018) == 0
    connection.execute.assert_called_once_with(
        SYNC_EXTERNAL_IDS_SQL, {"source_id": 1, "season": 2018}
    )
    sql = str(SYNC_EXTERNAL_IDS_SQL)
    assert "JOIN core.game_external_id" in sql
    assert "p.event_sequence = r.source_play_id" in sql
    assert "ON CONFLICT (source_id, external_game_id, external_play_id)" in sql
    assert "play_event_id IS DISTINCT FROM EXCLUDED.play_event_id" in sql
