"""Pre-registered Rest Context ablation feature contract."""

from dataclasses import dataclass
from pathlib import Path

from nfl_quant.features.team_game_rest_context.definitions import (
    PREDICTORS,
    VERSION,
)
from nfl_quant.models.game_feature_matrix.definitions import (
    MODEL_FEATURE_COLUMNS,
)

EXPERIMENT_VERSION = "spread_home_margin_rest_context_ablation_v1"

REST_CONTEXT_VERSION = VERSION

CONTROL_COLUMNS = tuple(MODEL_FEATURE_COLUMNS)

REST_CONTEXT_COLUMNS = tuple(
    f"{side}_{field}"
    for side in ("home", "away")
    for field in PREDICTORS
)

TREATMENT_COLUMNS = CONTROL_COLUMNS + REST_CONTEXT_COLUMNS

BOOTSTRAP_RESAMPLES = 20_000
BOOTSTRAP_SEED = 42

DEFAULT_OUTPUT_DIR = (
    Path("outputs/experiments")
    / EXPERIMENT_VERSION
)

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
    "rest_predicted_home_margin",
    "rest_error",
    "rest_absolute_error",
    "rest_squared_error",
    "absolute_error_improvement",
    "squared_error_improvement",
)


@dataclass(frozen=True)
class Cohort:
    name: str
    seasons: tuple[int, ...]
    temporal_standard: str


PRIMARY_COHORT = Cohort(
    name="primary_canonical_chronology",
    seasons=tuple(range(2018, 2026)),
    temporal_standard=(
        "current canonical core.game event chronology; "
        "no historical schedule-revision reconstruction"
    ),
)


def validate_feature_contract() -> None:
    if len(CONTROL_COLUMNS) != 120:
        raise ValueError(
            "Frozen control feature count drifted"
        )

    if len(PREDICTORS) != 5:
        raise ValueError(
            "Frozen Rest Context feature count drifted"
        )

    if len(REST_CONTEXT_COLUMNS) != 10:
        raise ValueError(
            "Rest treatment feature count drifted"
        )

    if len(TREATMENT_COLUMNS) != 130:
        raise ValueError(
            "Frozen treatment feature count drifted"
        )

    if len(set(TREATMENT_COLUMNS)) != 130:
        raise ValueError(
            "Duplicate Rest ablation feature columns"
        )