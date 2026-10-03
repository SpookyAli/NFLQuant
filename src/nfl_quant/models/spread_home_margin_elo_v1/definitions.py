"""Exact production identities and ordered raw predictor contract."""

from pathlib import Path

from nfl_quant.features.team_game_elo_context.definitions import VERSION as HISTORICAL_ELO_VERSION
from nfl_quant.features.team_game_elo_prospective.definitions import (
    VERSION as PROSPECTIVE_ELO_VERSION,
)
from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION as MATRIX_VERSION,
)
from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.spread_home_margin.definitions import RIDGE_ALPHA as RIDGE_ALPHA
from nfl_quant.models.spread_home_margin.definitions import SPREAD_TARGET as TARGET_NAME

MODEL_VERSION = "spread_home_margin_ridge_elo_v1"
ELO_FEATURE_COLUMNS = ("home_pregame_elo_rating", "away_pregame_elo_rating")
FEATURE_COLUMNS = (*MODEL_FEATURE_COLUMNS, *ELO_FEATURE_COLUMNS)
DEFAULT_ARTIFACT_DIR = Path("artifacts/spread_home_margin_elo_v1/prospective")
DEFAULT_OUTPUT_DIR = Path("outputs/models/spread_home_margin_elo_v1/prospective")
PREDICTION_COLUMNS = (
    "game_id",
    "season",
    "week",
    "kickoff_at",
    "home_team_id",
    "away_team_id",
    "predicted_home_margin",
)


def feature_contract():
    if len(MODEL_FEATURE_COLUMNS) != 120:
        raise ValueError("Matrix feature contract must contain 120 predictors")
    if len(ELO_FEATURE_COLUMNS) != 2:
        raise ValueError("Elo feature contract must contain two predictors")
    if len(FEATURE_COLUMNS) != 122:
        raise ValueError("Full feature contract must contain 122 predictors")
    if len(set(FEATURE_COLUMNS)) != len(FEATURE_COLUMNS):
        raise ValueError("Duplicate feature names")
    if FEATURE_COLUMNS[:120] != tuple(MODEL_FEATURE_COLUMNS):
        raise ValueError("Matrix feature order mismatch")
    expected_elo = ("home_pregame_elo_rating", "away_pregame_elo_rating")
    if FEATURE_COLUMNS[-2:] != expected_elo or tuple(ELO_FEATURE_COLUMNS) != expected_elo:
        raise ValueError("Elo feature order must be HOME then AWAY")
    return dict(
        model_version=MODEL_VERSION,
        matrix_version=MATRIX_VERSION,
        historical_elo_version=HISTORICAL_ELO_VERSION,
        prospective_elo_version=PROSPECTIVE_ELO_VERSION,
        target_name=TARGET_NAME,
        matrix_feature_columns=tuple(MODEL_FEATURE_COLUMNS),
        elo_feature_columns=ELO_FEATURE_COLUMNS,
        feature_columns=FEATURE_COLUMNS,
        ridge_alpha=RIDGE_ALPHA,
        solver="svd",
    )
