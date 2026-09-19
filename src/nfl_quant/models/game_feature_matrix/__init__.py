"""Explicit shared game-matrix contracts and publication API."""

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MATRIX_STORAGE_NAMES,
    MODEL_FEATURE_COLUMNS,
    MODEL_METADATA_COLUMNS,
    MODEL_TARGET_COLUMNS,
)
from nfl_quant.models.game_feature_matrix.publisher import (
    GameModelMatrixPublicationResult,
    publish_game_model_matrix,
)

__all__ = [
    "GAME_MODEL_MATRIX_VERSION",
    "MATRIX_STORAGE_NAMES",
    "MODEL_FEATURE_COLUMNS",
    "MODEL_METADATA_COLUMNS",
    "MODEL_TARGET_COLUMNS",
    "GameModelMatrixPublicationResult",
    "publish_game_model_matrix",
]
