"""Canonical game reads and version-scoped null-safe feature persistence."""

from sqlalchemy import text

from nfl_quant.features.team_game_pbp.definitions import validate_batch_size
from nfl_quant.features.team_game_rest_context.definitions import (
    FIELDS,
    KEY,
    SOURCE_FIELDS,
    VERSION,
)

LOAD_GAMES_SQL = text(f"""
    SELECT {", ".join(SOURCE_FIELDS)} FROM core.game WHERE season = :season
    ORDER BY kickoff_at, game_id
""")
LOAD_STORED_SQL = text("""
    SELECT f.* FROM features.team_game_rest_context f JOIN core.game g USING(game_id)
    WHERE f.feature_version = :version AND (f.season = :season OR g.season = :season)
    ORDER BY f.target_kickoff_at, f.game_id, f.is_home DESC
""")
MUTABLE = tuple(f for f in FIELDS if f not in KEY)
UPSERT_SQL = text(
    f"INSERT INTO features.team_game_rest_context ({', '.join(FIELDS)}) "
    f"VALUES ({', '.join(':' + f for f in FIELDS)}) "
    f"ON CONFLICT ({', '.join(KEY)}) DO UPDATE SET "
    + ", ".join(f"{f} = EXCLUDED.{f}" for f in MUTABLE)
    + ", updated_at = CURRENT_TIMESTAMP WHERE "
    + " OR ".join(f"team_game_rest_context.{f} IS DISTINCT FROM EXCLUDED.{f}" for f in MUTABLE)
)
DELETE_SQL = text("""
    DELETE FROM features.team_game_rest_context
    WHERE game_id = :game_id AND team_id = :team_id AND feature_version = :feature_version
""")


def load_games(connection, season):
    return [dict(r) for r in connection.execute(LOAD_GAMES_SQL, {"season": season}).mappings()]


def load_stored(connection, season):
    return [
        dict(r)
        for r in connection.execute(
            LOAD_STORED_SQL, {"season": season, "version": VERSION}
        ).mappings()
    ]


def synchronize(connection, season, rows, *, batch_size=1000):
    validate_batch_size(batch_size)
    desired = {tuple(r[k] for k in KEY) for r in rows}
    if len(desired) != len(rows):
        raise ValueError("Duplicate Rest Context output keys")
    if any(r["feature_version"] != VERSION or r["season"] != season for r in rows):
        raise ValueError("Rest output version/season mismatch")
    changed = 0
    for old in load_stored(connection, season):
        if tuple(old[k] for k in KEY) not in desired:
            changed += connection.execute(DELETE_SQL, {k: old[k] for k in KEY}).rowcount
    for start in range(0, len(rows), batch_size):
        for row in rows[start : start + batch_size]:
            changed += connection.execute(UPSERT_SQL, {k: row[k] for k in FIELDS}).rowcount
    return changed
