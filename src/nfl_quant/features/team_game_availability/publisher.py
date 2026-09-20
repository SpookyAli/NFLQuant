"""Atomic player and team availability publication for each requested season."""

from dataclasses import dataclass

from sqlalchemy import text

from nfl_quant.features.team_game_availability.builder import build_rows
from nfl_quant.features.team_game_availability.definitions import check_options
from nfl_quant.features.team_game_availability.repository import load_inputs, synchronize
from nfl_quant.features.team_game_pbp.definitions import normalize_seasons


@dataclass(frozen=True)
class PublicationResult:
    target_games: int
    player_rows: int
    team_rows: int
    rows_changed: int


def publish_availability(engine, seasons, *, batch_size=1000, modern_backfill_policy="reject"):
    check_options(batch_size, modern_backfill_policy)
    games_count = players_count = teams_count = changed = 0
    for season in normalize_seasons(seasons):
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
            with connection.begin():
                connection.execute(
                    text("SELECT pg_advisory_xact_lock(736241902, :season)"), {"season": season}
                )
                inputs = load_inputs(connection, season)
                player_rows, team_rows = build_rows(*inputs, policy=modern_backfill_policy)
                changed += synchronize(
                    connection, season, player_rows, team_rows, batch_size=batch_size
                )
                games_count += len(inputs[0])
                players_count += len(player_rows)
                teams_count += len(team_rows)
    return PublicationResult(games_count, players_count, teams_count, changed)
