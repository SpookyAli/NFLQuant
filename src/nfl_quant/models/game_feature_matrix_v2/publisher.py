"""Season-atomic publisher for the shared spread/totals input matrix."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.engine import Engine

from nfl_quant.features.team_game_pbp.definitions import normalize_seasons, validate_batch_size
from nfl_quant.features.team_game_pregame_pbp.definitions import (
    TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
)
from nfl_quant.models.game_feature_matrix_v2.builder import build_matrix_row
from nfl_quant.models.game_feature_matrix_v2.definitions import GAME_MODEL_MATRIX_V2_VERSION
from nfl_quant.models.game_feature_matrix_v2.repository import (
    MAX_BATCH_SIZE,
    load_matrix_sources,
    upsert_matrix_rows,
)


@dataclass(frozen=True, slots=True)
class GameModelMatrixPublicationResult:
    """Source version, target counts, label coverage, and actual persistence changes."""

    matrix_version: str
    source_feature_version: str
    target_games: int
    matrix_rows: int
    labeled_rows: int
    unlabeled_rows: int
    rows_changed: int


def publish_game_model_matrix_v2(
    engine: Engine, seasons: Sequence[int], batch_size: int = 500
) -> GameModelMatrixPublicationResult:
    """Validate all sources in each season's snapshot and commit that season atomically."""

    seasons = normalize_seasons(seasons)
    validate_batch_size(batch_size)
    batch_size = min(batch_size, MAX_BATCH_SIZE)
    target_games = matrix_rows = labeled_rows = unlabeled_rows = rows_changed = 0
    for season in seasons:
        with engine.connect() as connection:
            connection = connection.execution_options(isolation_level="REPEATABLE READ")
            with connection.begin():
                sources = load_matrix_sources(connection, season=season)
                pending = []
                seen = set()
                for source in sources:
                    game_id = source["game"]["game_id"]
                    if game_id in seen:
                        raise ValueError(f"Duplicate target game {game_id} in source query.")
                    seen.add(game_id)
                    row = build_matrix_row(**source)
                    pending.append(row)
                    target_games += 1
                    matrix_rows += 1
                    labeled_rows += row["target_home_margin"] is not None
                    unlabeled_rows += row["target_home_margin"] is None
                    if len(pending) == batch_size:
                        rows_changed += upsert_matrix_rows(connection, pending)
                        pending = []
                if pending:
                    rows_changed += upsert_matrix_rows(connection, pending)
    return GameModelMatrixPublicationResult(
        GAME_MODEL_MATRIX_V2_VERSION,
        TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
        target_games,
        matrix_rows,
        labeled_rows,
        unlabeled_rows,
        rows_changed,
    )
