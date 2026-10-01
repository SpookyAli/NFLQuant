"""Whole-request Elo publication with independent validation before commit."""

from dataclasses import dataclass

from sqlalchemy import text

from nfl_quant.features.team_game_elo_prospective import repository
from nfl_quant.features.team_game_elo_prospective.builder import build_rows
from nfl_quant.features.team_game_elo_prospective.validation import validate_rows
from nfl_quant.features.team_game_pbp.definitions import validate_batch_size

# Fixed, dedicated V1-wide domain; all overlapping replay requests serialize.
LOCK_SQL = text("SELECT pg_advisory_xact_lock(736241909, 1)")


@dataclass(frozen=True)
class PublicationResult:
    seasons: tuple[int, ...]
    covered_seasons: tuple[int, ...]
    target_games: int
    team_rows: int
    rows_changed: int


def publish_elo_prospective(engine, seasons, *, batch_size=1000):
    requested = repository.normalize_seasons(seasons)
    validate_batch_size(batch_size)
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
        with connection.begin():
            connection.execute(LOCK_SQL)
            replay = repository.load_replay_inputs(connection, requested)
            rows = build_rows(
                replay.games,
                covered_seasons=replay.covered_seasons,
                seasons=requested,
            )
            report = validate_rows(
                replay.games,
                rows,
                covered_seasons=replay.covered_seasons,
                seasons=requested,
            )
            if report["violation_count"]:
                raise ValueError(
                    f"Prospective Elo candidate validation failed: {report['violations']}"
                )
            changed = repository.synchronize(connection, requested, rows, batch_size=batch_size)
            stored = repository.load_stored(connection, requested)
            persisted = validate_rows(
                replay.games,
                stored,
                covered_seasons=replay.covered_seasons,
                seasons=requested,
            )
            if persisted["violation_count"]:
                raise ValueError(
                    f"Prospective Elo persisted validation failed: {persisted['violations']}"
                )
    return PublicationResult(
        requested,
        replay.covered_seasons,
        report["eligible_games"],
        report["expected_team_rows"],
        changed,
    )
