"""Bulk reads, SQL guards, and executable no-op behavior without PostgreSQL."""

from unittest.mock import MagicMock

from sqlalchemy import create_engine

from nfl_quant.features.team_game_pbp.definitions import TEAM_GAME_PBP_FEATURE_VERSION
from nfl_quant.features.team_game_pregame_pbp.calculator import calculate_target_features
from nfl_quant.features.team_game_pregame_pbp.definitions import FEATURE_FIELDS, SOURCE_VALUE_FIELDS
from nfl_quant.features.team_game_pregame_pbp.repository import (
    LOAD_HISTORY_SQL,
    LOAD_TARGET_GAMES_SQL,
    MAX_BATCH_SIZE,
    UPDATE_FIELDS,
    load_history,
    load_target_games,
    upsert_pregame_rows,
)


def test_target_and_history_filters_execute():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS core")
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS features")
        connection.exec_driver_sql(
            "CREATE TABLE core.game (game_id, home_team_id, away_team_id, season, "
            "kickoff_at, game_status)"
        )
        connection.exec_driver_sql("""
            INSERT INTO core.game VALUES
                (1, 1, 2, 2017, '2017-09-01', 'final'),
                (2, 1, 2, 2018, '2018-09-01', 'final'),
                (3, 1, 2, 2018, '2018-09-02', 'scheduled'),
                (4, 1, 2, 2018, '2018-09-03', 'in_progress'),
                (5, 1, 1, 2018, '2018-09-04', 'final'),
                (6, 1, 2, 2018, NULL, 'scheduled'),
                (7, NULL, 2, 2018, '2018-09-04', 'final')
        """)
        fields = ", ".join(SOURCE_VALUE_FIELDS)
        connection.exec_driver_sql(
            f"CREATE TABLE features.team_game_pbp (game_id, team_id, opponent_team_id, "
            f"feature_version, {fields}, updated_at, source_fingerprint)"
        )
        connection.exec_driver_sql(
            """
            INSERT INTO features.team_game_pbp (game_id, team_id, feature_version) VALUES
                (1, 1, ?), (1, 9, ?), (1, 1, 'other'), (2, 1, ?), (3, 1, ?), (4, 1, ?)
        """,
            (TEAM_GAME_PBP_FEATURE_VERSION,) * 5,
        )
        targets = load_target_games(connection, season=2018)
        assert [row["game_id"] for row in targets] == [2, 3]
        history = load_history(connection, team_ids=[1], max_target_kickoff="2018-09-01")
        assert [row["game_id"] for row in history] == [1]
        history = load_history(connection, team_ids=[1], max_target_kickoff="2018-09-05")
        assert [row["game_id"] for row in history] == [1, 2]
    engine.dispose()


def test_queries_only_use_foundation_and_game(target_factory):
    for statement in (LOAD_HISTORY_SQL, LOAD_TARGET_GAMES_SQL):
        sql = str(statement)
        assert "core.play_event" not in sql
        assert "raw." not in sql
        assert "game_result" not in sql
    assert "g.kickoff_at < :max_target_kickoff" in str(LOAD_HISTORY_SQL)
    connection = MagicMock()
    connection.execute.return_value.mappings.return_value.all.return_value = []
    assert (
        load_history(connection, team_ids=[], max_target_kickoff=target_factory()["kickoff_at"])
        == []
    )
    connection.execute.assert_not_called()
    load_history(connection, team_ids=[2, 1, 2], max_target_kickoff=target_factory()["kickoff_at"])
    assert connection.execute.call_args.args[1]["team_ids"] == [1, 2]
    assert (
        connection.execute.call_args.args[1]["source_feature_version"]
        == TEAM_GAME_PBP_FEATURE_VERSION
    )


def test_all_mutable_fields_guarded_and_batched(target_factory):
    connection = MagicMock()
    connection.execute.return_value.rowcount = 2
    assert upsert_pregame_rows(connection, calculate_target_features(target_factory(), {})) == 2
    connection.execute.assert_called_once()
    statement, parameters = connection.execute.call_args.args
    assert len(parameters) == 2 * len(FEATURE_FIELDS)
    sql = str(statement)
    assert "ON CONFLICT (game_id, team_id, feature_version)" in sql
    assert "updated_at = CURRENT_TIMESTAMP" in sql
    for field in UPDATE_FIELDS:
        assert f"features.team_game_pregame_pbp.{field} IS DISTINCT FROM EXCLUDED.{field}" in sql
    connection.reset_mock()
    upsert_pregame_rows(connection, [dict.fromkeys(FEATURE_FIELDS)] * (MAX_BATCH_SIZE + 1))
    assert connection.execute.call_count == 2
    assert all(len(call.args[1]) <= 60000 for call in connection.execute.call_args_list)
    connection.reset_mock()
    assert upsert_pregame_rows(connection, []) == 0
    connection.execute.assert_not_called()


def test_true_noop_and_target_metric_provenance_updates(target_factory):
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS features")
        connection.exec_driver_sql(
            f"CREATE TABLE features.team_game_pregame_pbp ({', '.join(FEATURE_FIELDS)}, "
            "updated_at DEFAULT 'original', UNIQUE (game_id, team_id, feature_version))"
        )
        rows = calculate_target_features(target_factory(), {})
        for row in rows:
            row["target_kickoff_at"] = row["target_kickoff_at"].isoformat()
        assert upsert_pregame_rows(connection, rows) == 2
        assert upsert_pregame_rows(connection, rows) == 0
        assert (
            connection.exec_driver_sql(
                "SELECT max(updated_at) FROM features.team_game_pregame_pbp"
            ).scalar_one()
            == "original"
        )
        for field, value in (
            ("target_kickoff_at", "2018-10-02T00:00:00+00:00"),
            ("opponent_team_id", 3),
            ("is_home", False),
            ("l3_offense_epa_per_play", 0.5),
            ("l3_offense_epa_per_play", None),
            ("source_max_updated_at", "2026-09-19T00:00:00+00:00"),
            ("source_fingerprint", "f" * 64),
        ):
            rows[0][field] = value
            assert upsert_pregame_rows(connection, rows) == 1
        before = connection.exec_driver_sql(
            "SELECT * FROM features.team_game_pregame_pbp ORDER BY team_id"
        ).all()
        assert upsert_pregame_rows(connection, rows) == 0
        assert (
            connection.exec_driver_sql(
                "SELECT * FROM features.team_game_pregame_pbp ORDER BY team_id"
            ).all()
            == before
        )
        assert len(before) == 2
    engine.dispose()
