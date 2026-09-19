"""Season-atomic publication of game-order PIT-safe rolling PBP features."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.engine import Engine

from nfl_quant.features.team_game_pbp.definitions import (
    TEAM_GAME_PBP_FEATURE_VERSION,
    normalize_seasons,
    validate_batch_size,
)
from nfl_quant.features.team_game_pregame_pbp.calculator import (
    build_history_index,
    calculate_target_features,
)
from nfl_quant.features.team_game_pregame_pbp.definitions import (
    TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
)
from nfl_quant.features.team_game_pregame_pbp.repository import (
    MAX_BATCH_SIZE,
    load_history,
    load_target_games,
    upsert_pregame_rows,
)


@dataclass(frozen=True, slots=True)
class TeamGamePregamePbpPublicationResult:
    """Targets, generated rows, and actual inserts/updates from one publication."""

    feature_version: str
    source_feature_version: str
    target_games: int
    feature_rows: int
    rows_changed: int


def publish_team_game_pregame_pbp_features(
    engine: Engine, seasons: Sequence[int], batch_size: int = 500
) -> TeamGamePregamePbpPublicationResult:
    """Read each season's targets/history once and persist in bounded batches.

    Repeatable read gives each season a consistent source snapshot. A failed
    season rolls back; earlier seasons remain committed. Concurrent write
    conflicts may require a rerun after the other publisher completes.
    """

    seasons = normalize_seasons(seasons)
    validate_batch_size(batch_size)
    batch_size = min(batch_size, MAX_BATCH_SIZE)
    target_games = feature_rows = rows_changed = 0
    for season in seasons:
        with engine.connect() as connection:
            connection = connection.execution_options(isolation_level="REPEATABLE READ")
            with connection.begin():
                targets = load_target_games(connection, season=season)
                if not targets:
                    continue
                teams = sorted(
                    {
                        target[field]
                        for target in targets
                        for field in ("home_team_id", "away_team_id")
                    }
                )
                histories = build_history_index(
                    load_history(
                        connection,
                        team_ids=teams,
                        max_target_kickoff=max(target["kickoff_at"] for target in targets),
                    )
                )
                pending = []
                for target in targets:
                    rows = calculate_target_features(target, histories)
                    pending.extend(rows)
                    target_games += 1
                    feature_rows += len(rows)
                    while len(pending) >= batch_size:
                        rows_changed += upsert_pregame_rows(connection, pending[:batch_size])
                        del pending[:batch_size]
                if pending:
                    rows_changed += upsert_pregame_rows(connection, pending)
    return TeamGamePregamePbpPublicationResult(
        TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
        TEAM_GAME_PBP_FEATURE_VERSION,
        target_games,
        feature_rows,
        rows_changed,
    )
