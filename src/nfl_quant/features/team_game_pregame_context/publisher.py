"""Season-atomic integration from one repeatable-read upstream snapshot."""

from dataclasses import dataclass

from sqlalchemy import text

from nfl_quant.features.team_game_pbp.definitions import normalize_seasons, validate_batch_size
from nfl_quant.features.team_game_pregame_context import repository
from nfl_quant.features.team_game_pregame_context.builder import build_rows


@dataclass(frozen=True)
class PublicationResult:
    seasons: tuple[int, ...]
    target_games: int
    team_rows: int
    rows_changed: int


def publish_pregame_context(engine, seasons, *, batch_size=1000):
    validate_batch_size(batch_size)
    seasons = tuple(normalize_seasons(seasons))
    targets = total = changed = 0
    for season in seasons:
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
            with connection.begin():
                connection.execute(
                    text("SELECT pg_advisory_xact_lock(736241907, :season)"), {"season": season}
                )
                games = repository.load_games(connection, season)
                rows = build_rows(
                    games,
                    repository.load_qb(connection, season),
                    repository.load_availability(connection, season),
                    repository.load_rest(connection, season),
                    repository.load_travel(connection, season),
                    repository.load_venue(connection, season),
                )
                if len(rows) != 2 * len(games):
                    raise ValueError("Expected exactly two integrated rows per target")
                changed += repository.synchronize(connection, season, rows, batch_size=batch_size)
                targets += len(games)
                total += len(rows)
    return PublicationResult(seasons, targets, total, changed)
