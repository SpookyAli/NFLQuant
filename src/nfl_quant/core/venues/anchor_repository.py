"""Persistence for canonical team-season venue anchors."""

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from nfl_quant.features.venue_travel_context.definitions import (
    ANCHOR_FIELDS,
)

LOAD_ANCHOR_SOURCE_ROWS_SQL = text(
    """
    WITH ranked_raw AS (
        SELECT
            r.*,
            ROW_NUMBER() OVER (
                PARTITION BY
                    r.source_id,
                    r.source_game_id
                ORDER BY
                    r.observed_at DESC,
                    r.ingested_at DESC,
                    r.raw_schedule_id DESC
            ) AS row_number
        FROM raw.nflverse_schedule AS r
        WHERE r.source_id = :source_id
          AND r.season = :season
    )
    SELECT
        g.game_id,
        r.source_game_id,
        g.season,
        g.home_team_id AS team_id,
        r.stadium_id,
        r.stadium
    FROM ranked_raw AS r
    JOIN core.game_external_id AS e
      ON e.source_id = r.source_id
     AND e.external_id = r.source_game_id
    JOIN core.game AS g
      ON g.game_id = e.game_id
    WHERE r.row_number = 1
      AND g.season = :season
      AND g.season_phase = 'regular'
      AND g.game_status <> 'cancelled'
      AND g.neutral_site IS FALSE
      AND r.location = 'Home'
    ORDER BY
        g.home_team_id,
        g.game_id
    """
)


LOAD_VENUE_IDS_SQL = text(
    """
    SELECT
        external_id AS stadium_id,
        venue_id
    FROM core.venue_external_id
    WHERE source_id = :source_id
    ORDER BY external_id
    """
)


LOAD_STORED_ANCHORS_SQL = text(
    """
    SELECT *
    FROM core.team_season_venue_anchor
    WHERE season = :season
    ORDER BY team_id
    """
)


UPSERT_ANCHOR_SQL = text(
    """
    INSERT INTO core.team_season_venue_anchor (
        team_id,
        season,
        venue_id,
        derivation_method,
        home_games_observed,
        source_fingerprint
    )
    VALUES (
        :team_id,
        :season,
        :venue_id,
        :derivation_method,
        :home_games_observed,
        :source_fingerprint
    )
    ON CONFLICT (team_id, season)
    DO UPDATE SET
        venue_id = EXCLUDED.venue_id,
        derivation_method = EXCLUDED.derivation_method,
        home_games_observed = EXCLUDED.home_games_observed,
        source_fingerprint = EXCLUDED.source_fingerprint,
        updated_at = CURRENT_TIMESTAMP
    WHERE
        team_season_venue_anchor.venue_id
            IS DISTINCT FROM EXCLUDED.venue_id
        OR team_season_venue_anchor.derivation_method
            IS DISTINCT FROM EXCLUDED.derivation_method
        OR team_season_venue_anchor.home_games_observed
            IS DISTINCT FROM EXCLUDED.home_games_observed
        OR team_season_venue_anchor.source_fingerprint
            IS DISTINCT FROM EXCLUDED.source_fingerprint
    """
)


DELETE_ANCHOR_SQL = text(
    """
    DELETE FROM core.team_season_venue_anchor
    WHERE team_id = :team_id
      AND season = :season
    """
)


def load_anchor_source_rows(
    connection: Connection,
    *,
    source_id: int,
    season: int,
) -> list[dict[str, Any]]:
    """Load current canonical regular-season home venue evidence."""

    return [
        dict(row)
        for row in connection.execute(
            LOAD_ANCHOR_SOURCE_ROWS_SQL,
            {
                "source_id": source_id,
                "season": season,
            },
        ).mappings()
    ]


def load_venue_ids(
    connection: Connection,
    *,
    source_id: int,
) -> dict[str, int]:
    """Load stadium_id to canonical venue_id mappings."""

    rows = connection.execute(
        LOAD_VENUE_IDS_SQL,
        {
            "source_id": source_id,
        },
    ).mappings()

    result: dict[str, int] = {}

    for row in rows:
        stadium_id = str(
            row["stadium_id"]
        )

        if stadium_id in result:
            raise ValueError(
                f"Duplicate venue mapping: {stadium_id}"
            )

        result[stadium_id] = int(
            row["venue_id"]
        )

    return result


def load_stored_anchors(
    connection: Connection,
    season: int,
) -> list[dict[str, Any]]:
    """Load stored anchors for one season."""

    return [
        dict(row)
        for row in connection.execute(
            LOAD_STORED_ANCHORS_SQL,
            {
                "season": season,
            },
        ).mappings()
    ]


def synchronize_anchors(
    connection: Connection,
    *,
    season: int,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    """Synchronize one complete season of anchors."""

    desired_keys = {
        (
            int(row["team_id"]),
            int(row["season"]),
        )
        for row in rows
    }

    if len(desired_keys) != len(rows):
        raise ValueError(
            "Duplicate team-season anchor output keys"
        )

    if any(
        int(row["season"]) != season
        for row in rows
    ):
        raise ValueError(
            "Anchor output season mismatch"
        )

    changed = 0

    for old in load_stored_anchors(
        connection,
        season,
    ):
        key = (
            int(old["team_id"]),
            int(old["season"]),
        )

        if key not in desired_keys:
            changed += connection.execute(
                DELETE_ANCHOR_SQL,
                {
                    "team_id": old["team_id"],
                    "season": old["season"],
                },
            ).rowcount

    for row in rows:
        changed += connection.execute(
            UPSERT_ANCHOR_SQL,
            {
                field: row[field]
                for field in ANCHOR_FIELDS
            },
        ).rowcount

    return changed