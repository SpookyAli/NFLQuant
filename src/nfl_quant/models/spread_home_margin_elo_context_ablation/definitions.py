"""Frozen predictor order, population, and future reporting constants."""

from dataclasses import dataclass
from pathlib import Path

from nfl_quant.features.team_game_elo_context.definitions import VERSION
from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS

EXPERIMENT_VERSION = "spread_home_margin_elo_context_ablation_v1"
ELO_CONTEXT_VERSION = VERSION
CONTROL_COLUMNS = tuple(MODEL_FEATURE_COLUMNS)
ELO_CONTEXT_COLUMNS = ("home_pregame_elo_rating", "away_pregame_elo_rating")
TREATMENT_COLUMNS = CONTROL_COLUMNS + ELO_CONTEXT_COLUMNS

BOOTSTRAP_RESAMPLES = 20_000
BOOTSTRAP_SEED = 42
BOOTSTRAP_CONFIDENCE_LEVEL = 0.95
BOOTSTRAP_METHOD = "paired game-level percentile"
DEFAULT_OUTPUT_DIR = Path("outputs/experiments") / EXPERIMENT_VERSION


@dataclass(frozen=True)
class Cohort:
    name: str
    seasons: tuple[int, ...]
    temporal_standard: str


COHORTS = {
    "primary": Cohort(
        "primary_canonical_chronology",
        tuple(range(2018, 2026)),
        "current canonical game-order chronology; no historical source-revision reconstruction",
    ),
}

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


def validate_feature_contract():
    """Reject any change to the frozen raw feature blocks."""
    if (len(CONTROL_COLUMNS), len(ELO_CONTEXT_COLUMNS), len(TREATMENT_COLUMNS)) != (120, 2, 122):
        raise ValueError("Frozen Elo ablation feature counts drifted")
    if any(len(set(block)) != len(block) for block in (CONTROL_COLUMNS, TREATMENT_COLUMNS)):
        raise ValueError("Duplicate feature columns")
    if (
        CONTROL_COLUMNS != tuple(MODEL_FEATURE_COLUMNS)
        or ELO_CONTEXT_COLUMNS != ("home_pregame_elo_rating", "away_pregame_elo_rating")
        or TREATMENT_COLUMNS != CONTROL_COLUMNS + ELO_CONTEXT_COLUMNS
    ):
        raise ValueError("Frozen feature order drifted")
    forbidden = {
        "home_minus_away_elo",
        "elo_difference",
        "expected_home_win_probability",
        "expected_away_win_probability",
        "games_prior",
        "season_games_prior",
    }
    if forbidden.intersection(TREATMENT_COLUMNS) or any(
        "elo" in column.lower() and column not in ELO_CONTEXT_COLUMNS
        for column in TREATMENT_COLUMNS
    ):
        raise ValueError("Forbidden Elo-derived predictor")
