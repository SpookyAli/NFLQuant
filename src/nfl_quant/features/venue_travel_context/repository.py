"""Persistence for Venue & Travel Context V1."""

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from nfl_quant.features.team_game_pbp.definitions import (
    validate_batch_size,
)
from nfl_quant.features.venue_travel_context.definitions import (
    GAME_VENUE_FIELDS,
    GAME_VENUE_KEY,
    GAME_VENUE_VERSION,
    TEAM_TRAVEL_FIELDS,
    TEAM_TRAVEL_KEY,
    TEAM_TRAVEL_VERSION,
)

LOAD_TARGET_GAMES_SQL = text(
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
        g.season,
        g.kickoff_at,
        g.home_team_id,
        g.away_team_id,
        r.source_game_id,
        r.stadium_id,
        o.venue_id AS override_venue_id,
        o.source_fingerprint
            AS override_source_fingerprint
    FROM ranked_raw AS r
    JOIN core.game_external_id AS e
      ON e.source_id = r.source_id
     AND e.external_id = r.source_game_id
    JOIN core.game AS g
      ON g.game_id = e.game_id
    LEFT JOIN core.game_venue_override AS o
      ON o.source_id = r.source_id
     AND o.source_game_id = r.source_game_id
    WHERE r.row_number = 1
      AND g.season = :season
      AND g.season_phase IN (
          'regular',
          'postseason'
      )
      AND g.game_status IN (
          'final',
          'scheduled'
      )
    ORDER BY
        g.kickoff_at,
        g.game_id
    """
)


LOAD_VENUES_SQL = text(
    """
    SELECT
        e.external_id AS stadium_id,
        v.venue_id,
        v.venue_key,
        v.canonical_name,
        v.latitude,
        v.longitude,
        v.elevation_m,
        v.iana_timezone,
        v.country_code,
        v.source_fingerprint
    FROM core.venue AS v
    LEFT JOIN core.venue_external_id AS e
      ON e.venue_id = v.venue_id
     AND e.source_id = :source_id
    ORDER BY
        v.venue_id,
        e.external_id
    """
)


LOAD_ANCHORS_SQL = text(
    """
    SELECT
        team_id,
        season,
        venue_id,
        derivation_method,
        home_games_observed,
        source_fingerprint
    FROM core.team_season_venue_anchor
    WHERE season = :season
    ORDER BY team_id
    """
)


LOAD_STORED_GAME_VENUE_SQL = text(
    """
    SELECT f.*
    FROM features.game_venue_context AS f
    JOIN core.game AS g
      ON g.game_id = f.game_id
    WHERE f.feature_version = :version
      AND (
          f.season = :season
          OR g.season = :season
      )
    ORDER BY
        f.target_kickoff_at,
        f.game_id
    """
)


LOAD_STORED_TEAM_TRAVEL_SQL = text(
    """
    SELECT f.*
    FROM features.team_game_travel_context AS f
    JOIN core.game AS g
      ON g.game_id = f.game_id
    WHERE f.feature_version = :version
      AND (
          f.season = :season
          OR g.season = :season
      )
    ORDER BY
        f.target_kickoff_at,
        f.game_id,
        f.is_home DESC,
        f.team_id
    """
)


GAME_VENUE_MUTABLE = tuple(
    field
    for field in GAME_VENUE_FIELDS
    if field not in GAME_VENUE_KEY
)


TEAM_TRAVEL_MUTABLE = tuple(
    field
    for field in TEAM_TRAVEL_FIELDS
    if field not in TEAM_TRAVEL_KEY
)


UPSERT_GAME_VENUE_SQL = text(
    f"""
    INSERT INTO features.game_venue_context (
        {", ".join(GAME_VENUE_FIELDS)}
    )
    VALUES (
        {", ".join(":" + field for field in GAME_VENUE_FIELDS)}
    )
    ON CONFLICT (
        {", ".join(GAME_VENUE_KEY)}
    )
    DO UPDATE SET
        {
            ", ".join(
                f"{field} = EXCLUDED.{field}"
                for field in GAME_VENUE_MUTABLE
            )
        },
        updated_at = CURRENT_TIMESTAMP
    WHERE
        {
            " OR ".join(
                "game_venue_context."
                f"{field} IS DISTINCT FROM "
                f"EXCLUDED.{field}"
                for field in GAME_VENUE_MUTABLE
            )
        }
    """
)


UPSERT_TEAM_TRAVEL_SQL = text(
    f"""
    INSERT INTO features.team_game_travel_context (
        {", ".join(TEAM_TRAVEL_FIELDS)}
    )
    VALUES (
        {", ".join(":" + field for field in TEAM_TRAVEL_FIELDS)}
    )
    ON CONFLICT (
        {", ".join(TEAM_TRAVEL_KEY)}
    )
    DO UPDATE SET
        {
            ", ".join(
                f"{field} = EXCLUDED.{field}"
                for field in TEAM_TRAVEL_MUTABLE
            )
        },
        updated_at = CURRENT_TIMESTAMP
    WHERE
        {
            " OR ".join(
                "team_game_travel_context."
                f"{field} IS DISTINCT FROM "
                f"EXCLUDED.{field}"
                for field in TEAM_TRAVEL_MUTABLE
            )
        }
    """
)


DELETE_GAME_VENUE_SQL = text(
    """
    DELETE FROM features.game_venue_context
    WHERE game_id = :game_id
      AND feature_version = :feature_version
    """
)


DELETE_TEAM_TRAVEL_SQL = text(
    """
    DELETE FROM features.team_game_travel_context
    WHERE game_id = :game_id
      AND team_id = :team_id
      AND feature_version = :feature_version
    """
)


def load_target_games(
    connection: Connection,
    *,
    source_id: int,
    season: int,
) -> list[dict[str, Any]]:
    """Load target games and current physical stadium IDs."""

    return [
        dict(row)
        for row in connection.execute(
            LOAD_TARGET_GAMES_SQL,
            {
                "source_id": source_id,
                "season": season,
            },
        ).mappings()
    ]


def load_venues(
    connection: Connection,
    *,
    source_id: int,
) -> list[dict[str, Any]]:
    """Load canonical venue geography and source mappings."""

    return [
        dict(row)
        for row in connection.execute(
            LOAD_VENUES_SQL,
            {
                "source_id": source_id,
            },
        ).mappings()
    ]


def load_anchors(
    connection: Connection,
    *,
    season: int,
) -> list[dict[str, Any]]:
    """Load canonical team-season home venue anchors."""

    return [
        dict(row)
        for row in connection.execute(
            LOAD_ANCHORS_SQL,
            {
                "season": season,
            },
        ).mappings()
    ]


def load_stored_game_venue(
    connection: Connection,
    *,
    season: int,
) -> list[dict[str, Any]]:
    """Load stored Game Venue Context V1 rows."""

    return [
        dict(row)
        for row in connection.execute(
            LOAD_STORED_GAME_VENUE_SQL,
            {
                "season": season,
                "version": GAME_VENUE_VERSION,
            },
        ).mappings()
    ]


def load_stored_team_travel(
    connection: Connection,
    *,
    season: int,
) -> list[dict[str, Any]]:
    """Load stored Team Travel Context V1 rows."""

    return [
        dict(row)
        for row in connection.execute(
            LOAD_STORED_TEAM_TRAVEL_SQL,
            {
                "season": season,
                "version": TEAM_TRAVEL_VERSION,
            },
        ).mappings()
    ]


def build_venue_maps(
    venues: Sequence[Mapping[str, Any]],
) -> tuple[
    dict[str, Mapping[str, Any]],
    dict[int, Mapping[str, Any]],
]:
    """Build validated venue lookup maps."""

    by_stadium_id: dict[
        str,
        Mapping[str, Any],
    ] = {}

    by_venue_id: dict[
        int,
        Mapping[str, Any],
    ] = {}

    for venue in venues:
        venue_id = int(
            venue["venue_id"]
        )

        existing = by_venue_id.get(
            venue_id
        )

        if existing is not None:
            comparable_fields = (
                "latitude",
                "longitude",
                "elevation_m",
                "iana_timezone",
                "country_code",
                "source_fingerprint",
            )

            if any(
                existing[field] != venue[field]
                for field in comparable_fields
            ):
                raise ValueError(
                    f"Inconsistent canonical venue_id: {venue_id}"
                )

        by_venue_id[
            venue_id
        ] = venue

        stadium_value = venue.get(
            "stadium_id"
        )

        if stadium_value is None:
            continue

        stadium_id = str(
            stadium_value
        ).strip()

        if not stadium_id:
            continue

        if stadium_id in by_stadium_id:
            raise ValueError(
                f"Duplicate stadium_id mapping: {stadium_id}"
            )

        by_stadium_id[
            stadium_id
        ] = venue

    return (
        by_stadium_id,
        by_venue_id,
    )


def build_anchor_map(
    anchors: Sequence[Mapping[str, Any]],
) -> dict[
    tuple[int, int],
    Mapping[str, Any],
]:
    """Build validated season/team anchor lookup."""

    result: dict[
        tuple[int, int],
        Mapping[str, Any],
    ] = {}

    for anchor in anchors:
        key = (
            int(anchor["season"]),
            int(anchor["team_id"]),
        )

        if key in result:
            raise ValueError(
                f"Duplicate team-season anchor: {key}"
            )

        result[key] = anchor

    return result


def synchronize_game_venue(
    connection: Connection,
    *,
    season: int,
    rows: Sequence[Mapping[str, Any]],
    batch_size: int = 1000,
) -> int:
    """Synchronize one complete season of Game Venue V1."""

    validate_batch_size(
        batch_size
    )

    desired = {
        tuple(
            row[field]
            for field in GAME_VENUE_KEY
        )
        for row in rows
    }

    if len(desired) != len(rows):
        raise ValueError(
            "Duplicate Game Venue Context output keys"
        )

    if any(
        row["feature_version"]
        != GAME_VENUE_VERSION
        or int(row["season"]) != season
        for row in rows
    ):
        raise ValueError(
            "Game Venue Context version/season mismatch"
        )

    changed = 0

    for old in load_stored_game_venue(
        connection,
        season=season,
    ):
        key = tuple(
            old[field]
            for field in GAME_VENUE_KEY
        )

        if key not in desired:
            changed += connection.execute(
                DELETE_GAME_VENUE_SQL,
                {
                    field: old[field]
                    for field in GAME_VENUE_KEY
                },
            ).rowcount

    for start in range(
        0,
        len(rows),
        batch_size,
    ):
        for row in rows[
            start : start + batch_size
        ]:
            changed += connection.execute(
                UPSERT_GAME_VENUE_SQL,
                {
                    field: row[field]
                    for field in GAME_VENUE_FIELDS
                },
            ).rowcount

    return changed


def synchronize_team_travel(
    connection: Connection,
    *,
    season: int,
    rows: Sequence[Mapping[str, Any]],
    batch_size: int = 1000,
) -> int:
    """Synchronize one complete season of Team Travel V1."""

    validate_batch_size(
        batch_size
    )

    desired = {
        tuple(
            row[field]
            for field in TEAM_TRAVEL_KEY
        )
        for row in rows
    }

    if len(desired) != len(rows):
        raise ValueError(
            "Duplicate Team Travel Context output keys"
        )

    if any(
        row["feature_version"]
        != TEAM_TRAVEL_VERSION
        or int(row["season"]) != season
        for row in rows
    ):
        raise ValueError(
            "Team Travel Context version/season mismatch"
        )

    changed = 0

    for old in load_stored_team_travel(
        connection,
        season=season,
    ):
        key = tuple(
            old[field]
            for field in TEAM_TRAVEL_KEY
        )

        if key not in desired:
            changed += connection.execute(
                DELETE_TEAM_TRAVEL_SQL,
                {
                    field: old[field]
                    for field in TEAM_TRAVEL_KEY
                },
            ).rowcount

    for start in range(
        0,
        len(rows),
        batch_size,
    ):
        for row in rows[
            start : start + batch_size
        ]:
            changed += connection.execute(
                UPSERT_TEAM_TRAVEL_SQL,
                {
                    field: row[field]
                    for field in TEAM_TRAVEL_FIELDS
                },
            ).rowcount

    return changed