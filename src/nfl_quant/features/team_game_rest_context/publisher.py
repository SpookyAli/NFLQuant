"""Season-atomic canonical Rest Context publication."""

from dataclasses import dataclass

from sqlalchemy import text

from nfl_quant.features.team_game_pbp.definitions import normalize_seasons, validate_batch_size
from nfl_quant.features.team_game_rest_context.builder import build_rows
from nfl_quant.features.team_game_rest_context.repository import load_games, synchronize


@dataclass(frozen=True)
class PublicationResult:
    target_games: int
    team_rows: int
    rows_changed: int


def publish_rest_context(engine, seasons, *, batch_size=1000):
    validate_batch_size(batch_size)
    targets = total = changed = 0
    for season in normalize_seasons(seasons):
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
            with connection.begin():
                connection.execute(
                    text("SELECT pg_advisory_xact_lock(736241904, :season)"), {"season": season}
                )
                rows = build_rows(load_games(connection, season))
                changed += synchronize(connection, season, rows, batch_size=batch_size)
                targets += len(rows) // 2
                total += len(rows)
    return PublicationResult(targets, total, changed)
