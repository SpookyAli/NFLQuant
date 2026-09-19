"""Ordered, versioned matchup interaction and report contracts."""

from pathlib import Path

from nfl_quant.features.team_game_pregame_pbp.definitions import WINDOWS
from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS

MATCHUP_FEATURE_VERSION = "spread_matchup_interactions_v1"
SPREAD_HOME_MARGIN_V2_VERSION = "spread_home_margin_ridge_matchup_v2"
MATCHUP_METRIC_PAIRS = {
    "epa_per_play": ("offense_epa_per_play", "defense_epa_allowed_per_play"),
    "success_rate": ("offense_success_rate", "defense_success_rate_allowed"),
    "explosive_rate": ("offense_explosive_rate", "defense_explosive_rate_allowed"),
    "dropback_rate": ("offense_dropback_rate", "defense_dropback_rate_faced"),
    "neutral_dropback_rate": ("neutral_dropback_rate", "neutral_dropback_rate_faced"),
    "plays_per_drive": ("offense_plays_per_drive", "defense_plays_per_drive_allowed"),
    "avg_game_clock_seconds_between_plays": (
        "offense_avg_game_clock_seconds_between_plays",
        "defense_avg_game_clock_seconds_between_plays_allowed",
    ),
    "plays_per_game": ("offense_plays_per_game", "defense_plays_per_game"),
    "drives_per_game": ("offense_drives_per_game", "defense_drives_faced_per_game"),
}
MATCHUP_INTERACTION_COLUMNS = tuple(
    f"matchup_interaction_{window}_{metric}"
    for window in WINDOWS
    for metric in MATCHUP_METRIC_PAIRS
)
# Positions in the original standardized predictors. Imputation indicators follow them.
MATCHUP_INDICES = tuple(
    tuple(
        MODEL_FEATURE_COLUMNS.index(column)
        for column in (
            f"home_{window}_{offense}",
            f"away_{window}_{defense}",
            f"away_{window}_{offense}",
            f"home_{window}_{defense}",
        )
    )
    for window in WINDOWS
    for offense, defense in MATCHUP_METRIC_PAIRS.values()
)
DEFAULT_OUTPUT_DIR = Path("outputs/models/spread_home_margin_v2")
DEFAULT_ARTIFACT_DIR = Path("artifacts/spread_home_margin_v2")
PREDICTION_COLUMNS = (
    "game_id",
    "season",
    "kickoff_at",
    "home_team_id",
    "away_team_id",
    "actual_home_margin",
    "predicted_home_margin_v2",
    "error_v2",
    "absolute_error_v2",
    "squared_error_v2",
    "predicted_home_margin_v1",
    "error_v1",
    "absolute_error_v1",
    "squared_error_v1",
    "benchmark_predicted_home_margin",
    "benchmark_error",
)
