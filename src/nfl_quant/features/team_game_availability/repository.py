"""Bulk reads and null-safe writes; callers own the season transaction."""

from sqlalchemy import text

from nfl_quant.features.player_game_availability.contract import VERSION as PLAYER_VERSION
from nfl_quant.features.team_game_availability.definitions import KEY, PLAYER_KEY, VERSION


def load_inputs(connection, season):
    games = [
        dict(r)
        for r in connection.execute(
            text("""
        SELECT game_id, season, week, season_phase, round_code, kickoff_at,
               home_team_id, away_team_id FROM core.game
        WHERE season = :season AND game_status IN ('final', 'scheduled')
          AND kickoff_at IS NOT NULL AND home_team_id IS NOT NULL AND away_team_id IS NOT NULL
          AND home_team_id <> away_team_id
        ORDER BY kickoff_at, game_id
    """),
            {"season": season},
        ).mappings()
    ]
    raw = [
        dict(r)
        for r in connection.execute(
            text("""
        SELECT r.* FROM raw.nflverse_injury_report r JOIN meta.source s USING(source_id)
        WHERE source_partition_season = :season AND s.source_code = 'nflverse'
    """),
            {"season": season},
        ).mappings()
    ]
    mappings = [
        dict(r)
        for r in connection.execute(
            text("""
        SELECT source_id, external_id, team_id, valid_from, valid_to
        FROM core.team_external_id
    """)
        ).mappings()
    ]
    external = [
        dict(r)
        for r in connection.execute(
            text("SELECT namespace, external_id, player_id FROM core.player_external_id")
        ).mappings()
    ]
    players = set(connection.execute(text("SELECT player_id FROM core.player")).scalars())
    return games, raw, mappings, external, players


def load_stored(connection, season):
    result = []
    for table, version in (
        ("player_game_availability", PLAYER_VERSION),
        ("team_game_availability", VERSION),
    ):
        result.append(
            [
                dict(r)
                for r in connection.execute(
                    text(f"""
            SELECT f.* FROM features.{table} f JOIN core.game g USING(game_id)
            WHERE g.season = :season AND f.feature_version = :version
        """),
                    {"season": season, "version": version},
                ).mappings()
            ]
        )
    return tuple(result)


def upsert_sql(table, fields, key):
    if table not in {"player_game_availability", "team_game_availability"}:
        raise ValueError("Unknown availability table")
    mutable = [f for f in fields if f not in key]
    return text(
        f"INSERT INTO features.{table} ({', '.join(fields)}) "
        f"VALUES ({', '.join(':' + f for f in fields)}) "
        f"ON CONFLICT ({', '.join(key)}) DO UPDATE SET "
        + ", ".join(f"{f} = EXCLUDED.{f}" for f in mutable)
        + ", updated_at = CURRENT_TIMESTAMP WHERE "
        + " OR ".join(f"{table}.{f} IS DISTINCT FROM EXCLUDED.{f}" for f in mutable)
    )


def synchronize(connection, season, player_rows, team_rows, *, batch_size):
    """Remove stale selections, retaining unchanged rows and their creation/update clocks."""
    changed = 0
    old_players, old_teams = load_stored(connection, season)
    for table, key, rows, old in (
        ("player_game_availability", PLAYER_KEY, player_rows, old_players),
        ("team_game_availability", KEY, team_rows, old_teams),
    ):
        desired = {tuple(r[k] for k in key) for r in rows}
        if len(desired) != len(rows):
            raise ValueError("Duplicate availability output keys")
        for row in old:
            if tuple(row[k] for k in key) not in desired:
                changed += connection.execute(
                    text(
                        f"DELETE FROM features.{table} WHERE "
                        + " AND ".join(f"{k} = :{k}" for k in key)
                    ),
                    {k: row[k] for k in key},
                ).rowcount
        if rows:
            statement = upsert_sql(table, tuple(rows[0]), key)
            for start in range(0, len(rows), batch_size):
                # Single-row rowcounts remain reliable across psycopg configurations.
                for row in rows[start : start + batch_size]:
                    changed += connection.execute(statement, row).rowcount
    return changed
