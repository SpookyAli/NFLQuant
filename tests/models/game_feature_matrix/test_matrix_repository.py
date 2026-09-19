"""Bulk target retention, parameter-safe batches, and no-op writes."""

from datetime import datetime
from unittest.mock import MagicMock

from sqlalchemy import create_engine, text

from nfl_quant.features.team_game_pregame_pbp.definitions import (
    TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
)
from nfl_quant.models.game_feature_matrix.builder import build_matrix_row
from nfl_quant.models.game_feature_matrix.definitions import (
    MATRIX_FIELDS,
    MATRIX_STORAGE_NAMES,
    PREGAME_SOURCE_FIELDS,
)
from nfl_quant.models.game_feature_matrix.repository import (
    LOAD_MATRIX_SOURCES_SQL,
    MAX_BATCH_SIZE,
    UPDATE_FIELDS,
    load_matrix_sources,
    load_stored_matrix,
    upsert_matrix_rows,
)


def test_source_query_retains_missing_and_extra_pairs():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS core")
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS features")
        connection.exec_driver_sql("""
            CREATE TABLE core.game (game_id, season, season_phase, week, kickoff_at,
                home_team_id, away_team_id, game_status, neutral_site)
        """)
        connection.exec_driver_sql("""
            INSERT INTO core.game VALUES
                (1, 2018, 'regular', 1, '2018-09-01', 10, 20, 'final', 0),
                (2, 2018, 'regular', 2, '2018-09-08', 10, 20, 'scheduled', 0),
                (3, 2018, 'regular', 3, '2018-09-15', 10, 20, 'in_progress', 0),
                (4, 2019, 'regular', 1, '2019-09-01', 10, 20, 'final', 0)
        """)
        connection.exec_driver_sql(
            "CREATE TABLE core.game_result (game_id, home_score, away_score)"
        )
        connection.exec_driver_sql("INSERT INTO core.game_result VALUES (2, 30, 10)")
        connection.exec_driver_sql(
            f"CREATE TABLE features.team_game_pregame_pbp ({', '.join(PREGAME_SOURCE_FIELDS)})"
        )
        insert = text("""
            INSERT INTO features.team_game_pregame_pbp (game_id, team_id, feature_version)
            VALUES (:game_id, :team_id, :feature_version)
        """)
        connection.execute(
            insert,
            [
                {
                    "game_id": 1,
                    "team_id": team_id,
                    "feature_version": TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
                }
                for team_id in (10, 20, 30)
            ],
        )
        connection.execute(insert, {"game_id": 1, "team_id": 10, "feature_version": "other"})
        sources = load_matrix_sources(connection, season=2018)
        assert [source["game"]["game_id"] for source in sources] == [1, 2]
        assert sources[0]["pair_count"] == 3
        assert sources[0]["home"]["team_id"] == 10
        assert sources[0]["away"]["team_id"] == 20
        assert sources[0]["result"] is None
        assert sources[1]["home"] is sources[1]["away"] is None
        # Scheduled result rows are not read into labels even if present.
        assert sources[1]["result"] is None
    engine.dispose()


def test_source_sql_market_and_timestamp_boundary():
    sql = str(LOAD_MATRIX_SOURCES_SQL)
    for forbidden in (
        "raw.",
        "core.play_event",
        "features.team_game_pbp",
        "spread_line",
        "total_line",
        "moneyline",
        "odds",
        "recorded_at",
        "g.updated_at",
    ):
        assert forbidden not in sql
    assert "LEFT JOIN core.game_result" in sql
    assert "LEFT JOIN pregame AS h" in sql and "LEFT JOIN pregame AS a" in sql


def test_batch_guard_and_parameter_limit(matrix_source_factory):
    connection = MagicMock()
    connection.execute.return_value.rowcount = 1
    row = build_matrix_row(**matrix_source_factory())
    assert upsert_matrix_rows(connection, [row, row]) == 1
    connection.execute.assert_called_once()
    statement, parameters = connection.execute.call_args.args
    assert len(parameters) == 2 * len(MATRIX_FIELDS)
    sql = str(statement)
    assert "ON CONFLICT (game_id, matrix_version)" in sql
    for field in UPDATE_FIELDS:
        field = MATRIX_STORAGE_NAMES.get(field, field)
        assert f"models.game_feature_matrix.{field} IS DISTINCT FROM EXCLUDED.{field}" in sql
    assert "updated_at = CURRENT_TIMESTAMP" in sql
    connection.reset_mock()
    upsert_matrix_rows(connection, [row] * 500)
    assert MAX_BATCH_SIZE < 500
    assert connection.execute.call_count == 2
    assert all(len(call.args[1]) <= 60000 for call in connection.execute.call_args_list)
    connection.reset_mock()
    assert upsert_matrix_rows(connection, []) == 0
    connection.execute.assert_not_called()


def test_actual_noop_and_semantic_changes(matrix_source_factory):
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS models")
        connection.exec_driver_sql(
            "CREATE TABLE models.game_feature_matrix ("
            + ", ".join(MATRIX_STORAGE_NAMES.get(field, field) for field in MATRIX_FIELDS)
            + ", game_feature_matrix_id, created_at, "
            "updated_at DEFAULT 'original', UNIQUE (game_id, matrix_version))"
        )
        row = build_matrix_row(**matrix_source_factory())
        # Explicit ISO conversion avoids SQLite's deprecated datetime adapter.
        row = {
            key: value.isoformat() if isinstance(value, datetime) else value
            for key, value in row.items()
        }
        assert upsert_matrix_rows(connection, [row]) == 1
        assert upsert_matrix_rows(connection, [row]) == 0
        assert (
            connection.exec_driver_sql(
                "SELECT updated_at FROM models.game_feature_matrix"
            ).scalar_one()
            == "original"
        )
        for field, value in (
            ("home_l3_offense_epa_per_play", 0.5),
            ("home_l3_offense_epa_per_play", None),
            ("target_home_margin", -10),
            ("neutral_site", True),
            ("week", 2),
            ("source_fingerprint", "f" * 64),
        ):
            # Actual values trigger updates even when fingerprint has not changed.
            row[field] = value
            assert upsert_matrix_rows(connection, [row]) == 1
        before = connection.exec_driver_sql("SELECT * FROM models.game_feature_matrix").all()
        assert upsert_matrix_rows(connection, [row]) == 0
        assert (
            connection.exec_driver_sql("SELECT * FROM models.game_feature_matrix").all() == before
        )
        assert len(before) == 1
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS core")
        connection.exec_driver_sql("CREATE TABLE core.game (game_id, season)")
        connection.exec_driver_sql("INSERT INTO core.game VALUES (10, 2018)")
        loaded = load_stored_matrix(connection, season=2018)
        for field in MATRIX_STORAGE_NAMES:
            assert field in loaded[0]
            assert loaded[0][field] == row[field]
    engine.dispose()
