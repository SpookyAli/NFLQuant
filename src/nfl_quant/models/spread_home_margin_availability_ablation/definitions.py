"""Pre-registered cohorts and ordered feature contracts."""

from dataclasses import dataclass
from pathlib import Path

from nfl_quant.features.team_game_availability.definitions import PREDICTORS, VERSION
from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS

EXPERIMENT_VERSION = "spread_home_margin_availability_ablation_v1"
AVAILABILITY_VERSION = VERSION
CONTROL_COLUMNS = tuple(MODEL_FEATURE_COLUMNS)
AVAILABILITY_COLUMNS = tuple(f"{side}_{field}" for side in ("home", "away") for field in PREDICTORS)
TREATMENT_COLUMNS = CONTROL_COLUMNS + AVAILABILITY_COLUMNS
BOOTSTRAP_RESAMPLES = 20_000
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
    "availability_predicted_home_margin",
    "availability_error",
    "availability_absolute_error",
    "availability_squared_error",
    "absolute_error_improvement",
    "squared_error_improvement",
)
EXCLUSION_COLUMNS = (
    "season",
    "game_id",
    "team_side",
    "coverage_status",
    "source_time_basis",
    "reason",
)


@dataclass(frozen=True)
class Cohort:
    name: str
    seasons: tuple[int, ...]
    temporal_standard: str


COHORTS = {
    "primary": Cohort(
        "primary_strict",
        tuple(range(2018, 2025)),
        "source-modification-time filtering over retained source records",
    ),
    "sensitivity": Cohort(
        "sensitivity_2025_backfill", tuple(range(2018, 2026)), "non_strict_week_aligned_sensitivity"
    ),
}


def validate_feature_contract():
    if len(CONTROL_COLUMNS) != 120 or len(PREDICTORS) != 9 or len(TREATMENT_COLUMNS) != 138:
        raise ValueError("Frozen availability ablation feature counts drifted")
    if len(set(TREATMENT_COLUMNS)) != 138:
        raise ValueError("Duplicate ablation feature columns")


def requested_cohorts(choice):
    if choice == "all":
        return tuple(COHORTS.values())
    if choice not in COHORTS:
        raise ValueError("cohort must be primary, sensitivity or all")
    return (COHORTS[choice],)
