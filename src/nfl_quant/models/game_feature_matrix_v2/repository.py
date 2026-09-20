"""V2-only writes in the shared table, preserving logical long-column aliases."""

from collections import defaultdict

from sqlalchemy import text

from nfl_quant.features.team_game_qb_context.definitions import (
    PREDICTIVE_FEATURE_COLUMNS,
    QB_CONTEXT_VERSION,
)
from nfl_quant.models.game_feature_matrix.definitions import MATRIX_STORAGE_NAMES
from nfl_quant.models.game_feature_matrix.repository import load_matrix_sources as load_pbp_sources
from nfl_quant.models.game_feature_matrix_v2.definitions import (
    GAME_MODEL_MATRIX_V2_VERSION,
    MATRIX_FIELDS_V2,
)

QB_SOURCE_FIELDS = (
    "game_id",
    "team_id",
    "opponent_team_id",
    "is_home",
    "target_kickoff_at",
    "feature_version",
    "qb1_resolution_status",
    *PREDICTIVE_FEATURE_COLUMNS,
    "source_fingerprint",
    "updated_at",
)
MAX_BATCH_SIZE = 60000 // len(MATRIX_FIELDS_V2)


def load_matrix_sources(connection, *, season):
    sources = load_pbp_sources(connection, season=season)
    raw = connection.execute(
        text(f"""
        SELECT {", ".join("q." + f for f in QB_SOURCE_FIELDS)}
        FROM features.team_game_qb_context q JOIN core.game g ON g.game_id = q.game_id
        WHERE g.season = :season AND q.feature_version = :version
    """),
        {"season": season, "version": QB_CONTEXT_VERSION},
    ).mappings()
    grouped = defaultdict(list)
    for row in raw:
        grouped[row["game_id"]].append(row)
    result = []
    for source in sources:
        pair = grouped[source["game"]["game_id"]]
        extended = {**source, "qb_pair_count": len(pair)}
        for side in ("home", "away"):
            matches = [r for r in pair if r["team_id"] == source["game"][f"{side}_team_id"]]
            if len(matches) > 1:
                raise ValueError("Duplicate QB source identity")
            extended[f"{side}_qb"] = matches[0] if matches else None
        result.append(extended)
    return result


def load_stored_matrix(connection, *, season):
    columns = ", ".join(
        f"m.{MATRIX_STORAGE_NAMES.get(f, f)} AS c{i}" for i, f in enumerate(MATRIX_FIELDS_V2)
    )
    rows = connection.execute(
        text(f"""
        SELECT {columns},
               m.created_at, m.updated_at
        FROM models.game_feature_matrix m JOIN core.game g ON g.game_id = m.game_id
        WHERE m.matrix_version = :version AND (m.season = :season OR g.season = :season)
        ORDER BY m.game_id
    """),
        {"version": GAME_MODEL_MATRIX_V2_VERSION, "season": season},
    ).mappings()
    return [
        {
            **{f: r[f"c{i}"] for i, f in enumerate(MATRIX_FIELDS_V2)},
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]


def upsert_matrix_rows(connection, records):
    if any(r["matrix_version"] != GAME_MODEL_MATRIX_V2_VERSION for r in records):
        raise ValueError("V2 publisher accepts only game_matrix_v2 rows")
    if len({r["game_id"] for r in records}) != len(records):
        raise ValueError("Duplicate V2 matrix keys")
    changed = 0
    physical = [MATRIX_STORAGE_NAMES.get(f, f) for f in MATRIX_FIELDS_V2]
    mutable = [f for f in physical if f not in ("game_id", "matrix_version")]
    guard = " OR ".join(
        f"models.game_feature_matrix.{f} IS DISTINCT FROM EXCLUDED.{f}" for f in mutable
    )
    for offset in range(0, len(records), MAX_BATCH_SIZE):
        batch = records[offset : offset + MAX_BATCH_SIZE]
        params = {f"{f}_{i}": row[f] for i, row in enumerate(batch) for f in MATRIX_FIELDS_V2}
        values = ", ".join(
            "(" + ", ".join(f":{f}_{i}" for f in MATRIX_FIELDS_V2) + ")" for i in range(len(batch))
        )
        changed += connection.execute(
            text(f"""
            INSERT INTO models.game_feature_matrix ({", ".join(physical)}) VALUES {values}
            ON CONFLICT (game_id, matrix_version) DO UPDATE SET
                {", ".join(f"{f} = EXCLUDED.{f}" for f in mutable)}, updated_at = CURRENT_TIMESTAMP
            WHERE {guard}
        """),
            params,
        ).rowcount
    return changed
