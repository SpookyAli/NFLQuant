"""Bulk source pairing and batched PostgreSQL game-matrix persistence."""

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from nfl_quant.features.team_game_pregame_pbp.definitions import (
    TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
)
from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_METADATA_FIELDS,
    GAME_MODEL_MATRIX_VERSION,
    MATRIX_FIELDS,
    MATRIX_STORAGE_NAMES,
    PREGAME_SOURCE_FIELDS,
)

LOAD_MATRIX_SOURCES_SQL = text(f"""
    WITH pregame AS (
        SELECT {", ".join("p." + field for field in PREGAME_SOURCE_FIELDS)},
            count(*) OVER (PARTITION BY p.game_id) AS pair_count
        FROM features.team_game_pregame_pbp AS p
        JOIN core.game AS g ON g.game_id = p.game_id
        WHERE g.season = :season AND g.game_status IN ('final', 'scheduled')
            AND p.feature_version = :source_feature_version
    )
    SELECT {", ".join("g." + field for field in GAME_METADATA_FIELDS)}, g.neutral_site,
        r.game_id AS result_game_id, r.home_score, r.away_score,
        {
    ", ".join(
        f"{alias}.{field} AS {alias}{index}"
        for alias in ("h", "a")
        for index, field in enumerate(PREGAME_SOURCE_FIELDS)
    )
},
        coalesce(h.pair_count, a.pair_count, 0) AS pair_count
    FROM core.game AS g
    LEFT JOIN pregame AS h ON h.game_id = g.game_id AND h.team_id = g.home_team_id
    LEFT JOIN pregame AS a ON a.game_id = g.game_id AND a.team_id = g.away_team_id
    LEFT JOIN core.game_result AS r ON r.game_id = g.game_id AND g.game_status = 'final'
    WHERE g.season = :season AND g.game_status IN ('final', 'scheduled')
    ORDER BY g.kickoff_at, g.game_id
""")

KEY_FIELDS = ("game_id", "matrix_version")
UPDATE_FIELDS = tuple(field for field in MATRIX_FIELDS if field not in KEY_FIELDS)
# 500 wide matrix rows exceed PostgreSQL's parameter limit; cap physical batches.
MAX_BATCH_SIZE = 60000 // len(MATRIX_FIELDS)

LOAD_STORED_MATRIX_SQL = text(f"""
    SELECT {
    ", ".join(
        f'm.{MATRIX_STORAGE_NAMES.get(field, field)} AS "{field}"'
        if field not in MATRIX_STORAGE_NAMES
        else f"m.{MATRIX_STORAGE_NAMES[field]} AS stored_clock_{index}"
        for index, field in enumerate(MATRIX_FIELDS)
    )
}, m.game_feature_matrix_id, m.created_at, m.updated_at
    FROM models.game_feature_matrix AS m
    JOIN core.game AS g ON g.game_id = m.game_id
    WHERE m.matrix_version = :matrix_version
        AND (g.season = :season OR m.season = :season)
    ORDER BY m.game_id
""")


def load_matrix_sources(connection: Connection, *, season: int) -> list[dict[str, Any]]:
    """Keep every supported target, including missing feature/result joins for validation."""

    rows = (
        connection.execute(
            LOAD_MATRIX_SOURCES_SQL,
            {
                "season": season,
                "source_feature_version": TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
            },
        )
        .mappings()
        .all()
    )
    sources = []
    for row in rows:
        source = {
            "game": {field: row[field] for field in (*GAME_METADATA_FIELDS, "neutral_site")},
            "pair_count": row["pair_count"],
        }
        for side, alias in (("home", "h"), ("away", "a")):
            source[side] = (
                None
                if row[f"{alias}0"] is None
                else {
                    field: row[f"{alias}{index}"]
                    for index, field in enumerate(PREGAME_SOURCE_FIELDS)
                }
            )
        source["result"] = (
            None
            if row["result_game_id"] is None
            else {
                "game_id": row["result_game_id"],
                "home_score": row["home_score"],
                "away_score": row["away_score"],
            }
        )
        sources.append(source)
    return sources


def load_stored_matrix(connection: Connection, *, season: int) -> list[Mapping[str, Any]]:
    """Read stored rows for independent validation, including stale season metadata."""

    rows = list(
        connection.execute(
            LOAD_STORED_MATRIX_SQL,
            {
                "season": season,
                "matrix_version": GAME_MODEL_MATRIX_VERSION,
            },
        )
        .mappings()
        .all()
    )
    # PostgreSQL also truncates long SELECT aliases, so restore logical names in Python.
    result = []
    for raw in rows:
        row = dict(raw)
        for index, field in enumerate(MATRIX_FIELDS):
            if field in MATRIX_STORAGE_NAMES:
                row[field] = row.pop(f"stored_clock_{index}")
        result.append(row)
    return result


def upsert_matrix_rows(connection: Connection, records: Sequence[Mapping[str, Any]]) -> int:
    """Compare every persisted mutable field, not only the semantic fingerprint."""

    changed = 0
    for offset in range(0, len(records), MAX_BATCH_SIZE):
        batch = records[offset : offset + MAX_BATCH_SIZE]
        parameters = {
            f"{field}_{index}": row[field]
            for index, row in enumerate(batch)
            for field in MATRIX_FIELDS
        }
        values_sql = ", ".join(
            "(" + ", ".join(f":{field}_{index}" for field in MATRIX_FIELDS) + ")"
            for index in range(len(batch))
        )
        storage_fields = [MATRIX_STORAGE_NAMES.get(field, field) for field in MATRIX_FIELDS]
        storage_updates = [MATRIX_STORAGE_NAMES.get(field, field) for field in UPDATE_FIELDS]
        updates = ", ".join(f"{field} = EXCLUDED.{field}" for field in storage_updates)
        guard = " OR ".join(
            f"models.game_feature_matrix.{field} IS DISTINCT FROM EXCLUDED.{field}"
            for field in storage_updates
        )
        statement = text(f"""
            INSERT INTO models.game_feature_matrix ({", ".join(storage_fields)}) VALUES {values_sql}
            ON CONFLICT (game_id, matrix_version) DO UPDATE SET
                {updates}, updated_at = CURRENT_TIMESTAMP
            WHERE {guard}
        """)
        changed += connection.execute(statement, parameters).rowcount
    return changed
