"""Batched PostgreSQL persistence for canonical current-state play events."""

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

RAW_FIELDS = (
    "raw_pbp_id",
    "ingestion_run_id",
    "source_id",
    "source_game_id",
    "source_play_id",
    "source_drive",
    "season",
    "season_type",
    "week",
    "home_team",
    "away_team",
    "posteam",
    "defteam",
    "qtr",
    "down",
    "game_clock",
    "ydstogo",
    "yardline_100",
    "description",
    "play_type",
    "yards_gained",
    "shotgun",
    "no_huddle",
    "qb_dropback",
    "qb_scramble",
    "pass_length",
    "pass_location",
    "air_yards",
    "yards_after_catch",
    "run_location",
    "run_gap",
    "score_differential",
    "ep",
    "epa",
    "wp",
    "wpa",
    "observed_at",
    "source_record_hash",
)

# Rank every version of identities present in the requested season before filtering
# the winning season. A source correction to season must not revive an older version.
LATEST_RAW_CTE = f"""
    WITH season_identities AS (
        SELECT DISTINCT source_id, source_game_id, source_play_id
        FROM raw.nflverse_pbp
        WHERE source_id = :source_id AND season = :season
    ), ranked_plays AS (
        SELECT {", ".join("r." + field for field in RAW_FIELDS)},
            r.raw_payload -> 'play_deleted' AS play_deleted,
            ROW_NUMBER() OVER (
                PARTITION BY r.source_id, r.source_game_id, r.source_play_id
                ORDER BY r.observed_at DESC, r.ingested_at DESC, r.raw_pbp_id DESC
            ) AS row_number
        FROM raw.nflverse_pbp AS r
        JOIN season_identities AS i USING (source_id, source_game_id, source_play_id)
    ), latest_plays AS (
        SELECT {", ".join(RAW_FIELDS)}, play_deleted
        FROM ranked_plays
        WHERE row_number = 1 AND season = :season
    )
"""

LOAD_LATEST_RAW_PLAYS_SQL = text(
    LATEST_RAW_CTE + "SELECT * FROM latest_plays ORDER BY source_game_id, source_play_id"
)

LOAD_GAME_MAPPINGS_SQL = text("""
    SELECT e.external_id, g.game_id, g.home_team_id, g.away_team_id
    FROM core.game_external_id AS e
    JOIN core.game AS g ON g.game_id = e.game_id
    WHERE e.source_id = :source_id
""")

LOAD_TEAM_MAPPINGS_SQL = text("""
    SELECT external_id, team_id
    FROM core.team_external_id
    WHERE source_id = :source_id
""")

SYNC_EXTERNAL_IDS_SQL = text(
    LATEST_RAW_CTE
    + """
    INSERT INTO core.play_event_external_id (
        play_event_id, source_id, external_game_id, external_play_id
    )
    SELECT p.play_event_id, r.source_id, r.source_game_id, r.source_play_id
    FROM latest_plays AS r
    JOIN core.game_external_id AS g
        ON g.source_id = r.source_id AND g.external_id = r.source_game_id
    JOIN core.play_event AS p
        ON p.game_id = g.game_id AND p.event_sequence = r.source_play_id
    ON CONFLICT (source_id, external_game_id, external_play_id)
    DO UPDATE SET play_event_id = EXCLUDED.play_event_id
    WHERE core.play_event_external_id.play_event_id IS DISTINCT FROM EXCLUDED.play_event_id
"""
)

EVENT_FIELDS = (
    "game_id",
    "event_sequence",
    "drive_number",
    "quarter",
    "down",
    "game_clock",
    "quarter_seconds_remaining",
    "possession_team_id",
    "defense_team_id",
    "play_type",
    "description",
    "yards_to_go",
    "yardline_100",
    "yards_gained",
    "shotgun",
    "no_huddle",
    "qb_dropback",
    "qb_scramble",
    "pass_length",
    "pass_location",
    "air_yards",
    "yards_after_catch",
    "run_location",
    "run_gap",
    "score_differential",
    "ep",
    "epa",
    "wp",
    "wpa",
    "is_deleted",
    "source_id",
    "ingestion_run_id",
    "source_record_hash",
    "observed_at",
)

# Stay below PostgreSQL's 65,535 bind-parameter limit even for larger CLI batches.
MAX_BATCH_SIZE = 60000 // len(EVENT_FIELDS)


def iter_latest_raw_play_batches(
    connection: Connection, *, source_id: int, season: int, batch_size: int
) -> Iterator[Sequence[Mapping[str, Any]]]:
    """Stream only canonical input fields using a bounded server-side cursor."""

    with connection.execute(
        LOAD_LATEST_RAW_PLAYS_SQL,
        {"source_id": source_id, "season": season},
        execution_options={"yield_per": batch_size},
    ) as result:
        yield from result.mappings().partitions(batch_size)


def load_game_mappings(connection: Connection, *, source_id: int) -> list[Mapping[str, Any]]:
    """Load the source's game identities and participants once per season."""

    return list(
        connection.execute(LOAD_GAME_MAPPINGS_SQL, {"source_id": source_id}).mappings().all()
    )


def load_team_mappings(connection: Connection, *, source_id: int) -> list[Mapping[str, Any]]:
    """Load the source's unique team identities once per season."""

    return list(
        connection.execute(LOAD_TEAM_MAPPINGS_SQL, {"source_id": source_id}).mappings().all()
    )


def upsert_play_events(connection: Connection, records: Sequence[Mapping[str, Any]]) -> int:
    """Use multi-row INSERTs; unchanged hashes preserve stored provenance/timestamps."""

    changed = 0
    for offset in range(0, len(records), MAX_BATCH_SIZE):
        batch = records[offset : offset + MAX_BATCH_SIZE]
        parameters = {
            f"{field}_{index}": row[field]
            for index, row in enumerate(batch)
            for field in EVENT_FIELDS
        }
        rows_sql = ", ".join(
            "(" + ", ".join(f":{field}_{index}" for field in EVENT_FIELDS) + ")"
            for index in range(len(batch))
        )
        updates = ", ".join(
            f"{field} = EXCLUDED.{field}"
            for field in EVENT_FIELDS
            if field not in ("game_id", "event_sequence")
        )
        statement = text(f"""
            INSERT INTO core.play_event ({", ".join(EVENT_FIELDS)}) VALUES {rows_sql}
            ON CONFLICT (game_id, event_sequence) DO UPDATE SET
                {updates}, updated_at = CURRENT_TIMESTAMP
            WHERE core.play_event.source_record_hash IS DISTINCT FROM EXCLUDED.source_record_hash
        """)
        changed += connection.execute(statement, parameters).rowcount
    return changed


def sync_external_ids(connection: Connection, *, source_id: int, season: int) -> int:
    """Synchronize all latest source identities for a validated, published season."""

    return connection.execute(
        SYNC_EXTERNAL_IDS_SQL, {"source_id": source_id, "season": season}
    ).rowcount
