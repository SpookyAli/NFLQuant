"""Season-atomic publication of completed-game canonical PBP summaries."""

from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass

from sqlalchemy.engine import Engine

from nfl_quant.features.team_game_pbp.calculator import calculate_game_features
from nfl_quant.features.team_game_pbp.definitions import (
    TEAM_GAME_PBP_FEATURE_VERSION,
    normalize_seasons,
    validate_batch_size,
)
from nfl_quant.features.team_game_pbp.repository import (
    MAX_BATCH_SIZE,
    iter_game_events,
    upsert_feature_rows,
)


@dataclass(frozen=True, slots=True)
class TeamGamePbpPublicationResult:
    """Number of games, emitted perspectives, and actual persisted changes."""

    feature_version: str
    games_processed: int
    feature_rows: int
    rows_changed: int


def publish_team_game_pbp_features(
    engine: Engine, seasons: Sequence[int], batch_size: int = 500
) -> TeamGamePbpPublicationResult:
    """Publish each season atomically from a consistent canonical snapshot.

    Memory is bounded by one game plus database/output batches. Earlier seasons
    remain committed if a later one fails. A concurrent writer may cause a
    serialization failure; rerun after it completes.
    """

    seasons = normalize_seasons(seasons)
    validate_batch_size(batch_size)
    batch_size = min(batch_size, MAX_BATCH_SIZE)
    games_processed = feature_rows = rows_changed = 0
    for season in seasons:
        with engine.connect() as connection:
            connection = connection.execution_options(isolation_level="REPEATABLE READ")
            with connection.begin():
                pending = []
                with closing(
                    iter_game_events(connection, season=season, batch_size=batch_size)
                ) as games:
                    for events in games:
                        rows = calculate_game_features(events)
                        pending.extend(rows)
                        games_processed += 1
                        feature_rows += len(rows)
                        while len(pending) >= batch_size:
                            rows_changed += upsert_feature_rows(connection, pending[:batch_size])
                            del pending[:batch_size]
                if pending:
                    rows_changed += upsert_feature_rows(connection, pending)
    return TeamGamePbpPublicationResult(
        TEAM_GAME_PBP_FEATURE_VERSION, games_processed, feature_rows, rows_changed
    )
