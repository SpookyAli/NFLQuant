"""Version-scoped snapshot reads and season synchronization."""

from sqlalchemy import text

from nfl_quant.features.team_game_pbp.definitions import validate_batch_size
from nfl_quant.features.team_game_pregame_context.definitions import FIELDS, KEY, VERSION

LOAD_GAMES_SQL = text("""
    SELECT game_id, season, game_status, kickoff_at, home_team_id, away_team_id
    FROM core.game WHERE season = :season AND game_status IN ('final', 'scheduled')
      AND kickoff_at IS NOT NULL AND home_team_id IS NOT NULL AND away_team_id IS NOT NULL
      AND home_team_id <> away_team_id ORDER BY kickoff_at, game_id
""")
LOAD_STORED_SQL = text("""
    SELECT f.* FROM features.team_game_pregame_context f JOIN core.game g USING (game_id)
    WHERE f.feature_version = :version AND (f.season = :season OR g.season = :season)
    ORDER BY f.target_kickoff_at, f.game_id, f.is_home DESC
""")
MUTABLE = tuple(f for f in FIELDS if f not in KEY)
UPSERT_SQL = text(
    f"INSERT INTO features.team_game_pregame_context ({', '.join(FIELDS)}) "
    f"VALUES ({', '.join(':' + f for f in FIELDS)}) "
    f"ON CONFLICT ({', '.join(KEY)}) DO UPDATE SET "
    + ", ".join(f"{f} = EXCLUDED.{f}" for f in MUTABLE)
    + ", updated_at = CURRENT_TIMESTAMP WHERE "
    + " OR ".join(f"team_game_pregame_context.{f} IS DISTINCT FROM EXCLUDED.{f}" for f in MUTABLE)
)
DELETE_SQL = text("""
    DELETE FROM features.team_game_pregame_context
    WHERE game_id = :game_id AND team_id = :team_id AND feature_version = :feature_version
""")


def load_games(connection, season):
    return [dict(r) for r in connection.execute(LOAD_GAMES_SQL, {"season": season}).mappings()]


def _load_source(connection, season, table, version):
    # Join canonical games even for sources with season, so corrupted source season is visible.
    return [
        dict(r)
        for r in connection.execute(
            text(
                f"SELECT f.* FROM features.{table} f JOIN core.game g USING (game_id) "
                "WHERE g.season = :season AND f.feature_version = :version"
            ),
            {"season": season, "version": version},
        ).mappings()
    ]


def load_qb(connection, season):
    return _load_source(connection, season, "team_game_qb_context", "qb_starter_context_v1")


def load_availability(connection, season):
    return _load_source(connection, season, "team_game_availability", "team_game_availability_v1")


def load_rest(connection, season):
    return _load_source(connection, season, "team_game_rest_context", "team_game_rest_context_v1")


def load_travel(connection, season):
    return _load_source(
        connection, season, "team_game_travel_context", "team_game_travel_context_v1"
    )


def load_venue(connection, season):
    return _load_source(connection, season, "game_venue_context", "game_venue_context_v1")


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
        raise ValueError("Duplicate integrated output keys")
    if any(r["season"] != season or r["feature_version"] != VERSION for r in rows):
        raise ValueError("Integrated output version/season mismatch")
    changed = 0
    for old in load_stored(connection, season):
        if tuple(old[k] for k in KEY) not in desired:
            changed += connection.execute(DELETE_SQL, {k: old[k] for k in KEY}).rowcount
    # Individual statements use len(FIELDS) parameters, independent of requested batch size.
    for start in range(0, len(rows), batch_size):
        for row in rows[start : start + batch_size]:
            changed += connection.execute(UPSERT_SQL, {k: row[k] for k in FIELDS}).rowcount
    return changed
