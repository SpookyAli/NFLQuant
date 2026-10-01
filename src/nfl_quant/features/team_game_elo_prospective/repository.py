"""Elo source reads and semantic synchronization on a caller-owned transaction.

No connection creation, commits, Elo calculations, or transaction boundaries live
here. The future publisher owns snapshot isolation, locking, and full validation.
"""

from dataclasses import dataclass
from numbers import Integral

from sqlalchemy import bindparam, text

from nfl_quant.features.team_game_elo_prospective.definitions import (
    FIELDS,
    KEY,
    REPLAY_START_SEASON,
    VERSION,
)
from nfl_quant.features.team_game_pbp.definitions import validate_batch_size

LOAD_REPLAY_SQL = text("""
    SELECT g.game_id, g.season, g.season_phase, g.week, g.kickoff_at,
           g.home_team_id, g.away_team_id, g.neutral_site, g.game_status,
           r.home_score, r.away_score
    FROM core.game g
    LEFT JOIN core.game_result r ON r.game_id = g.game_id
    WHERE g.season >= :start_season AND g.season <= :max_season
    ORDER BY g.season, g.kickoff_at, g.game_id
""")
LOAD_STORED_SQL = text("""
    SELECT f.* FROM features.team_game_elo_prospective f
    WHERE f.feature_version = :version AND f.season IN :seasons
    ORDER BY f.target_kickoff_at, f.game_id, f.is_home DESC
""").bindparams(bindparam("seasons", expanding=True))
MUTABLE = tuple(field for field in FIELDS if field not in KEY)
UPSERT_SQL = text(
    f"INSERT INTO features.team_game_elo_prospective ({', '.join(FIELDS)}) "
    f"VALUES ({', '.join(':' + field for field in FIELDS)}) "
    f"ON CONFLICT ({', '.join(KEY)}) DO UPDATE SET "
    + ", ".join(f"{field} = EXCLUDED.{field}" for field in MUTABLE)
    + ", updated_at = CURRENT_TIMESTAMP WHERE "
    + "team_game_elo_prospective.season IN :publication_seasons AND ("
    + " OR ".join(
        f"team_game_elo_prospective.{field} IS DISTINCT FROM EXCLUDED.{field}" for field in MUTABLE
    )
    + ")"
).bindparams(bindparam("publication_seasons", expanding=True))
DELETE_SQL = text("""
    DELETE FROM features.team_game_elo_prospective
    WHERE game_id = :game_id AND team_id = :team_id AND feature_version = :feature_version
      AND season IN :seasons
""").bindparams(bindparam("seasons", expanding=True))
LOAD_CONFLICTS_SQL = text("""
    SELECT game_id, team_id, feature_version FROM features.team_game_elo_prospective
    WHERE feature_version = :version AND game_id IN :game_ids AND season NOT IN :seasons
""").bindparams(bindparam("game_ids", expanding=True), bindparam("seasons", expanding=True))


@dataclass(frozen=True)
class ReplayInputs:
    games: list[dict]
    covered_seasons: tuple[int, ...]


def normalize_seasons(requested_seasons):
    values = list(requested_seasons)
    if not values:
        raise ValueError("At least one requested season is required")
    if any(
        isinstance(value, bool) or not isinstance(value, Integral) or value < REPLAY_START_SEASON
        for value in values
    ):
        raise ValueError("Requested seasons must be integers >= 2018")
    return tuple(sorted({int(value) for value in values}))


def load_replay_inputs(connection, requested_seasons):
    """Coverage attests the intentional SQL scope, including seasons with no rows."""
    seasons = normalize_seasons(requested_seasons)
    games = [
        dict(row)
        for row in connection.execute(
            LOAD_REPLAY_SQL, {"start_season": REPLAY_START_SEASON, "max_season": seasons[-1]}
        ).mappings()
    ]
    return ReplayInputs(games, tuple(range(REPLAY_START_SEASON, seasons[-1] + 1)))


def load_stored(connection, requested_seasons):
    seasons = normalize_seasons(requested_seasons)
    return [
        dict(row)
        for row in connection.execute(
            LOAD_STORED_SQL, {"version": VERSION, "seasons": seasons}
        ).mappings()
    ]


def synchronize(connection, requested_seasons, rows, *, batch_size=1000):
    """Synchronize only requested seasons/VERSION; caller owns atomic rollback.

    Materialize all frozen fields before writes. Persistence clocks in supplied
    mappings are ignored. Existing game identities outside scope are rejected,
    regardless of team IDs.
    """
    seasons = normalize_seasons(requested_seasons)
    validate_batch_size(batch_size)
    desired_rows = [{field: row[field] for field in FIELDS} for row in rows]
    desired = {tuple(row[field] for field in KEY) for row in desired_rows}
    if len(desired) != len(desired_rows):
        raise ValueError("Duplicate Elo output keys")
    if any(
        row["feature_version"] != VERSION
        or isinstance(row["season"], bool)
        or not isinstance(row["season"], Integral)
        or row["season"] not in seasons
        for row in desired_rows
    ):
        raise ValueError("Elo output version/season mismatch")
    # Reject cross-scope game identities even when participant keys have changed.
    for start in range(0, len(desired_rows), batch_size):
        game_ids = sorted({r["game_id"] for r in desired_rows[start : start + batch_size]})
        conflicts = connection.execute(
            LOAD_CONFLICTS_SQL, {"version": VERSION, "seasons": seasons, "game_ids": game_ids}
        ).mappings()
        if next(iter(conflicts), None) is not None:
            raise ValueError("Prospective Elo game already belongs to an unrequested season")
    changed = 0
    for old in load_stored(connection, seasons):
        if tuple(old[field] for field in KEY) not in desired:
            changed += connection.execute(
                DELETE_SQL, {**{field: old[field] for field in KEY}, "seasons": seasons}
            ).rowcount
    for start in range(0, len(desired_rows), batch_size):
        for row in desired_rows[start : start + batch_size]:
            changed += connection.execute(
                UPSERT_SQL, {**row, "publication_seasons": seasons}
            ).rowcount
    return changed
