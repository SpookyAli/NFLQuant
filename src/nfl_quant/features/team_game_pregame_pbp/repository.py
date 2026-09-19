"""Bulk canonical target/history reads and batched PostgreSQL pregame persistence."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

from nfl_quant.features.team_game_pbp.definitions import TEAM_GAME_PBP_FEATURE_VERSION
from nfl_quant.features.team_game_pregame_pbp.definitions import FEATURE_FIELDS, SOURCE_VALUE_FIELDS

LOAD_TARGET_GAMES_SQL = text("""
    SELECT game_id, home_team_id, away_team_id, season, kickoff_at, game_status
    FROM core.game
    WHERE season = :season AND game_status IN ('final', 'scheduled')
        AND kickoff_at IS NOT NULL AND home_team_id IS NOT NULL AND away_team_id IS NOT NULL
        AND home_team_id <> away_team_id
    ORDER BY kickoff_at, game_id
""")

LOAD_HISTORY_SQL = text(f"""
    SELECT f.game_id, f.team_id, f.opponent_team_id, f.feature_version,
        g.season, g.kickoff_at, g.game_status,
        {", ".join("f." + field for field in SOURCE_VALUE_FIELDS)},
        f.updated_at, f.source_fingerprint
    FROM features.team_game_pbp AS f
    JOIN core.game AS g ON g.game_id = f.game_id
    WHERE f.feature_version = :source_feature_version AND f.team_id IN :team_ids
        AND g.game_status = 'final' AND g.kickoff_at < :max_target_kickoff
    ORDER BY f.team_id, g.kickoff_at, g.game_id
""").bindparams(bindparam("team_ids", expanding=True))

KEY_FIELDS = ("game_id", "team_id", "feature_version")
UPDATE_FIELDS = tuple(field for field in FEATURE_FIELDS if field not in KEY_FIELDS)
MAX_BATCH_SIZE = 60000 // len(FEATURE_FIELDS)


def load_target_games(connection: Connection, *, season: int) -> list[Mapping[str, Any]]:
    """Load valid final/scheduled targets for one requested season."""

    return list(connection.execute(LOAD_TARGET_GAMES_SQL, {"season": season}).mappings().all())


def load_history(
    connection: Connection, *, team_ids: Sequence[int], max_target_kickoff: datetime
) -> list[Mapping[str, Any]]:
    """Load all qualifying team history before the season's last target in one query."""

    if not team_ids:
        return []
    return list(
        connection.execute(
            LOAD_HISTORY_SQL,
            {
                "source_feature_version": TEAM_GAME_PBP_FEATURE_VERSION,
                "team_ids": sorted(set(team_ids)),
                "max_target_kickoff": max_target_kickoff,
            },
        )
        .mappings()
        .all()
    )


def upsert_pregame_rows(connection: Connection, records: Sequence[Mapping[str, Any]]) -> int:
    """Count actual changes using a null-safe comparison of all mutable columns."""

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
        guard = " OR ".join(
            f"features.team_game_pregame_pbp.{field} IS DISTINCT FROM EXCLUDED.{field}"
            for field in UPDATE_FIELDS
        )
        statement = text(f"""
            INSERT INTO features.team_game_pregame_pbp ({", ".join(FEATURE_FIELDS)})
            VALUES {rows_sql}
            ON CONFLICT (game_id, team_id, feature_version) DO UPDATE SET
                {updates}, updated_at = CURRENT_TIMESTAMP
            WHERE {guard}
        """)
        changed += connection.execute(statement, parameters).rowcount
    return changed
