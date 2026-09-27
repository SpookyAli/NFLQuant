"""Frozen source-derived feature order and historical populations."""

from dataclasses import dataclass
from pathlib import Path

from nfl_quant.features.team_game_pregame_context.definitions import (
    TEAM_CONTEXT_PREDICTORS,
    VERSION,
    validate_contract,
)
from nfl_quant.features.venue_travel_context.definitions import (
    GAME_VENUE_PREDICTORS,
)
from nfl_quant.features.venue_travel_context.definitions import (
    GAME_VENUE_VERSION as GAME_VENUE_VERSION,
)
from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION as GAME_MODEL_MATRIX_VERSION,
)
from nfl_quant.models.game_feature_matrix.definitions import (
    MODEL_FEATURE_COLUMNS,
)

EXPERIMENT_VERSION = "spread_home_margin_combined_pregame_context_ablation_v1"
CONTEXT_VERSION = VERSION
CONTROL_COLUMNS = tuple(MODEL_FEATURE_COLUMNS)
GAME_VENUE_COLUMNS = tuple(GAME_VENUE_PREDICTORS)
HOME_CONTEXT_COLUMNS = tuple(f"home_{field}" for field in TEAM_CONTEXT_PREDICTORS)
AWAY_CONTEXT_COLUMNS = tuple(f"away_{field}" for field in TEAM_CONTEXT_PREDICTORS)
ADDED_COLUMNS = (*GAME_VENUE_COLUMNS, *HOME_CONTEXT_COLUMNS, *AWAY_CONTEXT_COLUMNS)
TREATMENT_COLUMNS = (*CONTROL_COLUMNS, *ADDED_COLUMNS)
EXCLUSION_COLUMNS = (
    "season",
    "game_id",
    "team_side",
    "coverage_status",
    "source_time_basis",
    "reason",
)
EXCLUSION_REASONS = ("missing_source", "no_eligible_pregame_rows")
TEMPORAL_LIMITATIONS = (
    "PRIMARY names the Availability source-clock rule, not blanket strict PIT. "
    "QB weekly history lacks exact revision availability; modern QB uses retained "
    "pre-kickoff snapshots. Rest uses current canonical chronology. Venue/Travel "
    "uses current canonical resolution and frozen corrections without historical "
    "revision reconstruction. No complete Availability revision archive is assumed."
)


@dataclass(frozen=True)
class Cohort:
    name: str
    seasons: tuple[int, ...]
    temporal_standard: str
    temporal_limitations: str = TEMPORAL_LIMITATIONS


COHORTS = {
    "primary": Cohort(
        "primary_strict",
        tuple(range(2018, 2025)),
        "source-modification-time filtering over retained source records",
    ),
    "sensitivity": Cohort(
        "sensitivity_2025_backfill",
        tuple(range(2018, 2026)),
        "non_strict_week_aligned_sensitivity",
    ),
}


def requested_cohorts(choice):
    if choice == "all":
        return tuple(COHORTS.values())
    if choice not in COHORTS:
        raise ValueError("cohort must be primary, sensitivity or all")
    return (COHORTS[choice],)


def validate_feature_contract():
    validate_contract()
    expected = (
        *GAME_VENUE_PREDICTORS,
        *(f"home_{field}" for field in TEAM_CONTEXT_PREDICTORS),
        *(f"away_{field}" for field in TEAM_CONTEXT_PREDICTORS),
    )
    blocks = (
        CONTROL_COLUMNS,
        GAME_VENUE_COLUMNS,
        HOME_CONTEXT_COLUMNS,
        AWAY_CONTEXT_COLUMNS,
        ADDED_COLUMNS,
        TREATMENT_COLUMNS,
    )
    if tuple(map(len, blocks)) != (120, 2, 23, 23, 48, 168):
        raise ValueError("Frozen combined context feature counts drifted")
    if any(len(set(block)) != len(block) for block in blocks):
        raise ValueError("Duplicate feature columns")
    if (
        CONTROL_COLUMNS != tuple(MODEL_FEATURE_COLUMNS)
        or GAME_VENUE_COLUMNS != tuple(GAME_VENUE_PREDICTORS)
        or HOME_CONTEXT_COLUMNS != expected[2:25]
        or AWAY_CONTEXT_COLUMNS != expected[25:]
        or ADDED_COLUMNS != expected
        or TREATMENT_COLUMNS != (*CONTROL_COLUMNS, *ADDED_COLUMNS)
    ):
        raise ValueError("Frozen feature order drifted")


# Frozen statistical and treatment-neutral prediction contracts.
BOOTSTRAP_RESAMPLES = 20_000
BOOTSTRAP_SEED = 42
BOOTSTRAP_CONFIDENCE_LEVEL = 0.95
BOOTSTRAP_METHOD = "paired game-level percentile"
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
    "treatment_predicted_home_margin",
    "treatment_error",
    "treatment_absolute_error",
    "treatment_squared_error",
    "absolute_error_improvement",
    "squared_error_improvement",
)

# Cohort artifacts only; no production model output.
DEFAULT_OUTPUT_DIR = Path("outputs/experiments") / EXPERIMENT_VERSION
