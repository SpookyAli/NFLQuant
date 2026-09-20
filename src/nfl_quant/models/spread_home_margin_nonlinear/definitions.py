"""Versioned fixed estimator and output contracts; no tuning options."""

from pathlib import Path
from types import MappingProxyType

SPREAD_HOME_MARGIN_NONLINEAR_VERSION = "spread_home_margin_hgb_v1"
HGB_PARAMETERS = MappingProxyType(
    {
        "loss": "squared_error",
        "learning_rate": 0.05,
        "max_iter": 200,
        "max_leaf_nodes": 15,
        "min_samples_leaf": 20,
        "l2_regularization": 1.0,
        "early_stopping": False,
        "random_state": 42,
    }
)
DEFAULT_OUTPUT_DIR = Path("outputs/models/spread_home_margin_nonlinear_v1")
DEFAULT_ARTIFACT_DIR = Path("artifacts/spread_home_margin_nonlinear_v1")
PREDICTION_COLUMNS = (
    "game_id",
    "season",
    "kickoff_at",
    "home_team_id",
    "away_team_id",
    "actual_home_margin",
    "predicted_home_margin_hgb",
    "error_hgb",
    "absolute_error_hgb",
    "squared_error_hgb",
    "predicted_home_margin_v1",
    "error_v1",
    "absolute_error_v1",
    "squared_error_v1",
    "benchmark_predicted_home_margin",
    "benchmark_error",
)
