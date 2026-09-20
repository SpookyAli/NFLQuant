"""V1's immutable ordered contract plus home/away published QB context."""

from nfl_quant.features.team_game_qb_context.definitions import PREDICTIVE_FEATURE_COLUMNS
from nfl_quant.models.game_feature_matrix.definitions import (
    MATRIX_FIELDS,
    MODEL_FEATURE_COLUMNS,
    MODEL_TARGET_COLUMNS,
)

GAME_MODEL_MATRIX_V2_VERSION = "game_matrix_v2"
QB_CONTEXT_FEATURE_COLUMNS = tuple(
    f"{side}_{field}" for side in ("home", "away") for field in PREDICTIVE_FEATURE_COLUMNS
)
MODEL_FEATURE_COLUMNS_V2 = (*MODEL_FEATURE_COLUMNS, *QB_CONTEXT_FEATURE_COLUMNS)
QB_PROVENANCE_COLUMNS = (
    "qb_context_feature_version",
    "home_qb_source_fingerprint",
    "away_qb_source_fingerprint",
    "qb_source_max_updated_at",
)
MATRIX_FIELDS_V2 = (*MATRIX_FIELDS, *QB_CONTEXT_FEATURE_COLUMNS, *QB_PROVENANCE_COLUMNS)
SEMANTIC_FIELDS_V2 = tuple(
    f
    for f in MATRIX_FIELDS_V2
    if f not in ("source_fingerprint", "source_max_updated_at", "qb_source_max_updated_at")
)
__all__ = [
    "GAME_MODEL_MATRIX_V2_VERSION",
    "MODEL_FEATURE_COLUMNS_V2",
    "MODEL_TARGET_COLUMNS",
    "QB_CONTEXT_FEATURE_COLUMNS",
    "QB_PROVENANCE_COLUMNS",
    "MATRIX_FIELDS_V2",
    "SEMANTIC_FIELDS_V2",
]
