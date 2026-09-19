"""Database-free streaming and executable no-op persistence coverage."""

from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine

from nfl_quant.features.team_game_pbp.calculator import calculate_game_features
from nfl_quant.features.team_game_pbp.definitions import FEATURE_FIELDS, validate_batch_size
from nfl_quant.features.team_game_pbp.repository import (
    LOAD_GAME_EVENTS_SQL,
    MAX_BATCH_SIZE,
    UPDATE_FIELDS,
    iter_game_events,
    upsert_feature_rows,
)


@pytest.mark.parametrize("value", [0, -1, True, 1.5, "500", None])
def test_feature_batch_validation(value):
    with pytest.raises(ValueError, match="positive integer"):
        validate_batch_size(value)
    connection = MagicMock()
    with pytest.raises(ValueError, match="positive integer"):
        list(iter_game_events(connection, season=2018, batch_size=value))
    connection.execute.assert_not_called()


def test_stream_groups_games_across_fetch_boundaries():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS core")
        connection.exec_driver_sql(
            "CREATE TABLE core.game (game_id, home_team_id, away_team_id, season, game_status)"
        )
        connection.exec_driver_sql("""
            INSERT INTO core.game VALUES
                (1, 10, 20, 2018, 'final'), (2, 20, 30, 2018, 'final'),
                (3, 30, 40, 2018, 'in_progress'), (4, 40, 50, 2019, 'final'),
                (5, 50, 60, 2018, 'final')
        """)
        connection.exec_driver_sql("""
            CREATE TABLE core.play_event (
                play_event_id, game_id, event_sequence, drive_number, quarter,
                quarter_seconds_remaining, possession_team_id, defense_team_id,
                play_type, yards_gained, qb_dropback, qb_scramble, score_differential,
                epa, is_deleted, source_record_hash, observed_at
            )
        """)
        connection.exec_driver_sql("""
            INSERT INTO core.play_event (game_id, event_sequence, play_type, is_deleted) VALUES
                (2, 2, 'pass', 0), (1, 3, 'pass', 0), (1, 1, 'no_play', 0),
                (1, 2, 'run', 1), (3, 1, 'pass', 0), (4, 1, 'pass', 0)
        """)
        games = list(iter_game_events(connection, season=2018, batch_size=2))
        assert [[row["event_sequence"] for row in game] for game in games] == [[1, 2, 3], [2]]
        assert [game[0]["game_id"] for game in games] == [1, 2]
        assert games[0][0]["play_type"] == "no_play"
        assert games[0][1]["is_deleted"] == 1
    engine.dispose()


def test_stream_is_lazy_and_closes_cursor():
    connection = MagicMock()
    result = connection.execute.return_value.__enter__.return_value
    consumed = []

    def records():
        for game_id in (1, 1, 2, 2, 3):
            consumed.append(game_id)
            yield {"game_id": game_id}

    result.mappings.return_value = records()
    games = iter_game_events(connection, season=2018, batch_size=2)
    assert len(next(games)) == 2
    # groupby looks ahead one row, but does not consume the next whole game.
    assert consumed == [1, 1, 2]
    games.close()
    connection.execute.return_value.__exit__.assert_called_once()
    connection.execute.assert_called_once_with(
        LOAD_GAME_EVENTS_SQL, {"season": 2018}, execution_options={"yield_per": 2}
    )
    assert "raw." not in str(LOAD_GAME_EVENTS_SQL)


def test_batched_sql_guards_all_values(event_factory):
    connection = MagicMock()
    connection.execute.return_value.rowcount = 2
    rows = calculate_game_features([event_factory()])
    assert upsert_feature_rows(connection, rows) == 2
    connection.execute.assert_called_once()
    statement, parameters = connection.execute.call_args.args
    sql = str(statement)
    assert "ON CONFLICT (game_id, team_id, feature_version)" in sql
    assert "updated_at = CURRENT_TIMESTAMP" in sql
    for field in UPDATE_FIELDS:
        assert f"features.team_game_pbp.{field} IS DISTINCT FROM EXCLUDED.{field}" in sql
    assert len(parameters) == 2 * len(FEATURE_FIELDS)


def test_feature_batch_parameter_cap():
    connection = MagicMock()
    connection.execute.return_value.rowcount = 0
    assert (
        upsert_feature_rows(connection, [dict.fromkeys(FEATURE_FIELDS)] * (MAX_BATCH_SIZE + 1)) == 0
    )
    assert connection.execute.call_count == 2
    assert all(len(call.args[1]) <= 60000 for call in connection.execute.call_args_list)
    connection.reset_mock()
    assert upsert_feature_rows(connection, []) == 0
    connection.execute.assert_not_called()


def test_feature_noop_and_independent_value_changes(event_factory):
    """SQLite executes the same null-safe UPSERT subset without a PostgreSQL service."""

    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS features")
        connection.exec_driver_sql(
            f"CREATE TABLE features.team_game_pbp ({', '.join(FEATURE_FIELDS)}, "
            "updated_at DEFAULT 'original', UNIQUE (game_id, team_id, feature_version))"
        )
        rows = calculate_game_features([event_factory()])
        # SQLite's untyped test table uses explicit ISO strings instead of its
        # deprecated implicit datetime adapter. PostgreSQL receives datetimes.
        for row in rows:
            row["source_max_observed_at"] = row["source_max_observed_at"].isoformat()
        assert upsert_feature_rows(connection, rows) == 2
        assert upsert_feature_rows(connection, rows) == 0
        assert (
            connection.exec_driver_sql(
                "SELECT max(updated_at) FROM features.team_game_pbp"
            ).scalar_one()
            == "original"
        )
        # Recalculated values are compared even when source fingerprint is unchanged.
        rows[0]["offense_epa_total"] += 1
        assert upsert_feature_rows(connection, rows) == 1
        # Null-to-value and value-to-null transitions must also update.
        rows[0]["offense_avg_game_clock_seconds_between_plays"] = 0.0
        assert upsert_feature_rows(connection, rows) == 1
        rows[0]["offense_avg_game_clock_seconds_between_plays"] = None
        assert upsert_feature_rows(connection, rows) == 1
        rows[0]["source_fingerprint"] = "f" * 64
        assert upsert_feature_rows(connection, rows) == 1
        rows[0]["source_max_observed_at"] = (
            datetime.fromisoformat(rows[0]["source_max_observed_at"]) + timedelta(seconds=1)
        ).isoformat()
        assert upsert_feature_rows(connection, rows) == 1
        before = connection.exec_driver_sql(
            "SELECT * FROM features.team_game_pbp ORDER BY team_id"
        ).all()
        assert upsert_feature_rows(connection, rows) == 0
        assert (
            connection.exec_driver_sql(
                "SELECT * FROM features.team_game_pbp ORDER BY team_id"
            ).all()
            == before
        )
        assert (
            connection.exec_driver_sql("SELECT count(*) FROM features.team_game_pbp").scalar_one()
            == 2
        )
    engine.dispose()
