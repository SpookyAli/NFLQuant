"""Pre-registered Venue & Travel Context ablation feature contract."""

from dataclasses import dataclass
from pathlib import Path

from nfl_quant.features.venue_travel_context.definitions import (
    GAME_VENUE_PREDICTORS,
    TEAM_TRAVEL_PREDICTORS,
)
from nfl_quant.models.game_feature_matrix.definitions import (
    MODEL_FEATURE_COLUMNS,
)

EXPERIMENT_VERSION = (
    "spread_home_margin_venue_travel_context_ablation_v1"
)

CONTROL_COLUMNS = tuple(
    MODEL_FEATURE_COLUMNS
)

GAME_VENUE_COLUMNS = tuple(
    GAME_VENUE_PREDICTORS
)

TEAM_TRAVEL_COLUMNS = tuple(
    f"{side}_{field}"
    for side in (
        "home",
        "away",
    )
    for field in TEAM_TRAVEL_PREDICTORS
)

VENUE_TRAVEL_COLUMNS = (
    GAME_VENUE_COLUMNS
    + TEAM_TRAVEL_COLUMNS
)

TREATMENT_COLUMNS = (
    CONTROL_COLUMNS
    + VENUE_TRAVEL_COLUMNS
)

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
    "venue_travel_predicted_home_margin",
    "venue_travel_error",
    "venue_travel_absolute_error",
    "venue_travel_squared_error",
    "absolute_error_improvement",
    "squared_error_improvement",
)


@dataclass(frozen=True)
class Cohort:
    name: str
    seasons: tuple[int, ...]
    temporal_standard: str


PRIMARY_COHORT = Cohort(
    name="primary_canonical_venue_travel",
    seasons=tuple(
        range(
            2018,
            2026,
        )
    ),
    temporal_standard=(
        "current canonical core.game chronology and "
        "canonical Venue & Travel Context V1 resolution; "
        "includes frozen game venue corrections; "
        "no historical source-revision reconstruction"
    ),
)


def validate_feature_contract() -> None:
    if len(
        CONTROL_COLUMNS
    ) != 120:
        raise ValueError(
            "Frozen control feature count drifted"
        )

    if len(
        GAME_VENUE_COLUMNS
    ) != 2:
        raise ValueError(
            "Frozen Game Venue feature count drifted"
        )

    if len(
        TEAM_TRAVEL_PREDICTORS
    ) != 3:
        raise ValueError(
            "Frozen Team Travel feature count drifted"
        )

    if len(
        TEAM_TRAVEL_COLUMNS
    ) != 6:
        raise ValueError(
            "Frozen paired Team Travel feature count drifted"
        )

    if len(
        VENUE_TRAVEL_COLUMNS
    ) != 8:
        raise ValueError(
            "Venue & Travel treatment feature count drifted"
        )

    if len(
        TREATMENT_COLUMNS
    ) != 128:
        raise ValueError(
            "Frozen treatment feature count drifted"
        )

    if len(
        set(
            TREATMENT_COLUMNS
        )
    ) != 128:
        raise ValueError(
            "Duplicate Venue & Travel ablation columns"
        )