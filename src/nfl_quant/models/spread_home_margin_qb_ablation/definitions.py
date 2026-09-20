"""Fixed experiment settings; no model promotion or hyperparameter tuning."""

from pathlib import Path

EXPERIMENT_VERSION = "spread_home_margin_qb_context_ablation_v1"
BOOTSTRAP_RESAMPLES = 20000
BOOTSTRAP_SEED = 42
DEFAULT_OUTPUT_DIR = Path("outputs/experiments") / EXPERIMENT_VERSION
PREDICTION_COLUMNS = (
    "game_id",
    "season",
    "kickoff_at",
    "home_team_id",
    "away_team_id",
    "actual_home_margin",
    "control_predicted_home_margin",
    "control_error",
    "control_absolute_error",
    "control_squared_error",
    "qb_predicted_home_margin",
    "qb_error",
    "qb_absolute_error",
    "qb_squared_error",
    "absolute_error_improvement",
    "squared_error_improvement",
)
