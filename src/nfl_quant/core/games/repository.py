"""Persistence operations for canonical NFL games."""

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

LOAD_LATEST_RAW_GAMES_SQL = text(
    """
    WITH ranked_games AS (
        SELECT
            raw_schedule_id,
            ingestion_run_id,
            source_id,
            source_game_id,
            season,
            game_type,
            week,
            gameday,
            gametime,
            home_team,
            away_team,
            home_score,
            away_score,
            stadium,
            location,
            observed_at,
            ingested_at,
            ROW_NUMBER() OVER (
                PARTITION BY source_id, source_game_id
                ORDER BY
                    observed_at DESC,
                    ingested_at DESC,
                    raw_schedule_id DESC
            ) AS row_number
        FROM raw.nflverse_schedule
        WHERE source_id = :source_id
          AND season IN :seasons
    )
    SELECT
        raw_schedule_id,
        ingestion_run_id,
        source_id,
        source_game_id,
        season,
        game_type,
        week,
        gameday,
        gametime,
        home_team,
        away_team,
        home_score,
        away_score,
        stadium,
        location
    FROM ranked_games
    WHERE row_number = 1
    ORDER BY
        season,
        week,
        source_game_id
    """
).bindparams(
    bindparam(
        "seasons",
        expanding=True,
    )
)


LOAD_TEAM_MAPPINGS_SQL = text(
    """
    SELECT
        external_id,
        team_id,
        valid_from,
        valid_to
    FROM core.team_external_id
    WHERE source_id = :source_id
    """
)


FIND_GAME_BY_EXTERNAL_ID_SQL = text(
    """
    SELECT game_id
    FROM core.game_external_id
    WHERE source_id = :source_id
      AND external_id = :external_id
    """
)


INSERT_GAME_SQL = text(
    """
    INSERT INTO core.game (
        season,
        season_phase,
        week,
        round_code,
        kickoff_at,
        home_team_id,
        away_team_id,
        venue_name,
        neutral_site,
        game_status
    )
    VALUES (
        :season,
        :season_phase,
        :week,
        :round_code,
        :kickoff_at,
        :home_team_id,
        :away_team_id,
        :venue_name,
        :neutral_site,
        :game_status
    )
    ON CONFLICT ON CONSTRAINT uq_game_season_phase_week_teams
    DO UPDATE SET
        round_code = EXCLUDED.round_code,
        kickoff_at = EXCLUDED.kickoff_at,
        venue_name = EXCLUDED.venue_name,
        neutral_site = EXCLUDED.neutral_site,
        game_status = EXCLUDED.game_status,
        updated_at = CURRENT_TIMESTAMP
    RETURNING game_id
    """
)


UPDATE_GAME_SQL = text(
    """
    UPDATE core.game
    SET
        season = :season,
        season_phase = :season_phase,
        week = :week,
        round_code = :round_code,
        kickoff_at = :kickoff_at,
        home_team_id = :home_team_id,
        away_team_id = :away_team_id,
        venue_name = :venue_name,
        neutral_site = :neutral_site,
        game_status = :game_status,
        updated_at = CURRENT_TIMESTAMP
    WHERE game_id = :game_id
    """
)


UPSERT_GAME_EXTERNAL_ID_SQL = text(
    """
    INSERT INTO core.game_external_id (
        game_id,
        source_id,
        external_id
    )
    VALUES (
        :game_id,
        :source_id,
        :external_id
    )
    ON CONFLICT (source_id, external_id)
    DO UPDATE SET
        game_id = EXCLUDED.game_id
    """
)


UPSERT_GAME_RESULT_SQL = text(
    """
    INSERT INTO core.game_result (
        game_id,
        home_score,
        away_score,
        source_id,
        ingestion_run_id,
        available_at
    )
    VALUES (
        :game_id,
        :home_score,
        :away_score,
        :source_id,
        :ingestion_run_id,
        :available_at
    )
    ON CONFLICT (game_id)
    DO UPDATE SET
        home_score = EXCLUDED.home_score,
        away_score = EXCLUDED.away_score,
        source_id = EXCLUDED.source_id,
        ingestion_run_id = EXCLUDED.ingestion_run_id,
        available_at = COALESCE(
            EXCLUDED.available_at,
            core.game_result.available_at
        ),
        recorded_at = CURRENT_TIMESTAMP
    """
)


def load_latest_raw_games(
    connection: Connection,
    *,
    source_id: int,
    seasons: Sequence[int],
) -> list[Mapping[str, Any]]:
    """Load the latest raw version of each source game."""

    rows = connection.execute(
        LOAD_LATEST_RAW_GAMES_SQL,
        {
            "source_id": source_id,
            "seasons": list(seasons),
        },
    ).mappings().all()

    return list(rows)


def load_team_mappings(
    connection: Connection,
    *,
    source_id: int,
) -> list[Mapping[str, Any]]:
    """Load external team mappings for one source."""

    rows = connection.execute(
        LOAD_TEAM_MAPPINGS_SQL,
        {"source_id": source_id},
    ).mappings().all()

    return list(rows)


def find_game_id(
    connection: Connection,
    *,
    source_id: int,
    external_id: str,
) -> int | None:
    """Resolve an existing canonical game from its source identifier."""

    game_id = connection.execute(
        FIND_GAME_BY_EXTERNAL_ID_SQL,
        {
            "source_id": source_id,
            "external_id": external_id,
        },
    ).scalar_one_or_none()

    if game_id is None:
        return None

    return int(game_id)


def upsert_game(
    connection: Connection,
    *,
    source_id: int,
    external_id: str,
    values: Mapping[str, Any],
) -> int:
    """Insert or update one canonical game."""

    game_id = find_game_id(
        connection,
        source_id=source_id,
        external_id=external_id,
    )

    if game_id is not None:
        parameters = dict(values)
        parameters["game_id"] = game_id

        connection.execute(
            UPDATE_GAME_SQL,
            parameters,
        )

        return game_id

    game_id = connection.execute(
        INSERT_GAME_SQL,
        dict(values),
    ).scalar_one()

    return int(game_id)


def upsert_game_external_id(
    connection: Connection,
    *,
    game_id: int,
    source_id: int,
    external_id: str,
) -> None:
    """Synchronize a canonical game's external source identifier."""

    connection.execute(
        UPSERT_GAME_EXTERNAL_ID_SQL,
        {
            "game_id": game_id,
            "source_id": source_id,
            "external_id": external_id,
        },
    )


def upsert_game_result(
    connection: Connection,
    *,
    game_id: int,
    source_id: int,
    ingestion_run_id: int,
    home_score: int,
    away_score: int,
) -> None:
    """Synchronize a final canonical game result."""

    connection.execute(
        UPSERT_GAME_RESULT_SQL,
        {
            "game_id": game_id,
            "home_score": home_score,
            "away_score": away_score,
            "source_id": source_id,
            "ingestion_run_id": ingestion_run_id,
            "available_at": None,
        },
    )