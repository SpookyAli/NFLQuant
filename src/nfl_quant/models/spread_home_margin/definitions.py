"""Versioned, fixed home-margin baseline settings."""

from collections.abc import Sequence
from pathlib import Path

SPREAD_HOME_MARGIN_BASELINE_VERSION = "spread_home_margin_ridge_v1"
SPREAD_TARGET = "target_home_margin"
RIDGE_ALPHA = 10.0
DEFAULT_SEASONS = tuple(range(2018, 2026))
DEFAULT_OUTPUT_DIR = Path("outputs/models/spread_home_margin_baseline_v1")
DEFAULT_ARTIFACT_DIR = Path("artifacts/spread_home_margin_baseline_v1")
PREDICTION_COLUMNS = (
    "game_id",
    "season",
    "kickoff_at",
    "home_team_id",
    "away_team_id",
    "actual_home_margin",
    "predicted_home_margin",
    "error",
    "absolute_error",
    "squared_error",
    "benchmark_predicted_home_margin",
    "benchmark_error",
)


def normalize_training_seasons(seasons: Sequence[int]) -> tuple[int, ...]:
    """Require at least two distinct requested seasons in ascending order."""

    normalized = tuple(sorted({int(season) for season in seasons}))
    if len(normalized) < 2:
        raise ValueError("At least two distinct seasons are required for walk-forward evaluation.")
    return normalized
