"""Stream canonical games and batch-upsert completed-game feature rows."""

from collections.abc import Iterator, Mapping, Sequence
from itertools import groupby
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from nfl_quant.features.team_game_pbp.definitions import FEATURE_FIELDS, validate_batch_size

LOAD_GAME_EVENTS_SQL = text("""
    SELECT p.play_event_id, p.game_id, p.event_sequence, p.drive_number,
        p.quarter, p.quarter_seconds_remaining, p.possession_team_id,
        p.defense_team_id, p.play_type, p.yards_gained, p.qb_dropback,
        p.qb_scramble, p.score_differential, p.epa, p.is_deleted,
        p.source_record_hash, p.observed_at,
        g.home_team_id, g.away_team_id, g.season
    FROM core.play_event AS p
    JOIN core.game AS g ON g.game_id = p.game_id
    WHERE g.season = :season AND g.game_status = 'final'
    ORDER BY p.game_id, p.event_sequence
""")

# Leave headroom under PostgreSQL's 65,535 bind-parameter limit.
MAX_BATCH_SIZE = 60000 // len(FEATURE_FIELDS)
KEY_FIELDS = ("game_id", "team_id", "feature_version")
UPDATE_FIELDS = tuple(field for field in FEATURE_FIELDS if field not in KEY_FIELDS)


def iter_game_events(
    connection: Connection, *, season: int, batch_size: int = 500
) -> Iterator[list[Mapping[str, Any]]]:
    """Stream one completed game's full event set at a time, including deleted rows."""

    validate_batch_size(batch_size)
    with connection.execute(
        LOAD_GAME_EVENTS_SQL,
        {"season": season},
        execution_options={"yield_per": min(batch_size, MAX_BATCH_SIZE)},
    ) as result:
        for _, events in groupby(result.mappings(), key=lambda row: row["game_id"]):
            yield list(events)


def upsert_feature_rows(connection: Connection, records: Sequence[Mapping[str, Any]]) -> int:
    """Count actual inserts/updates; compare all mutable values with null-safe guards."""

    changed = 0
    for offset in range(0, len(records), MAX_BATCH_SIZE):
        batch = records[offset : offset + MAX_BATCH_SIZE]
        parameters = {
            f"{field}_{index}": row[field]
            for index, row in enumerate(batch)
            for field in FEATURE_FIELDS
        }
        rows_sql = ", ".join(
            "(" + ", ".join(f":{field}_{index}" for field in FEATURE_FIELDS) + ")"
            for index in range(len(batch))
        )
        updates = ", ".join(f"{field} = EXCLUDED.{field}" for field in UPDATE_FIELDS)
        # Also compare provenance timestamps/count and game perspective metadata:
        # identical hashes alone do not prove every calculated value is unchanged.
        guard = " OR ".join(
            f"features.team_game_pbp.{field} IS DISTINCT FROM EXCLUDED.{field}"
            for field in UPDATE_FIELDS
        )
        statement = text(f"""
            INSERT INTO features.team_game_pbp ({", ".join(FEATURE_FIELDS)}) VALUES {rows_sql}
            ON CONFLICT (game_id, team_id, feature_version) DO UPDATE SET
                {updates}, updated_at = CURRENT_TIMESTAMP
            WHERE {guard}
        """)
        changed += connection.execute(statement, parameters).rowcount
    return changed
