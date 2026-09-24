"""Frozen Team Game Pregame Context V1 semantic contract."""

from nfl_quant.features.team_game_availability.definitions import (
    PREDICTORS as AVAILABILITY_PREDICTORS,
)
from nfl_quant.features.team_game_qb_context.definitions import (
    PREDICTIVE_FEATURE_COLUMNS as QB_PREDICTORS,
)
from nfl_quant.features.team_game_rest_context.definitions import (
    PREDICTORS as REST_PREDICTORS,
)
from nfl_quant.features.venue_travel_context.definitions import (
    TEAM_TRAVEL_PREDICTORS,
)

VERSION = "team_game_pregame_context_v1"

KEY = (
    "game_id",
    "team_id",
    "feature_version",
)

TEAM_CONTEXT_PREDICTORS = (
    *QB_PREDICTORS,
    *AVAILABILITY_PREDICTORS,
    *REST_PREDICTORS,
    *TEAM_TRAVEL_PREDICTORS,
)

UPSTREAM_FINGERPRINT_FIELDS = (
    "qb_source_fingerprint",
    "availability_source_fingerprint",
    "rest_source_fingerprint",
    "travel_source_fingerprint",
    "game_venue_source_fingerprint",
)

DIAGNOSTIC_FIELDS = (
    "qb1_player_id",
    "qb1_resolution_status",
    "qb1_candidate_count",
    "availability_coverage_status",
    "availability_source_time_basis",
    "anchor_venue_id",
    "target_venue_id",
)

FIELDS = (
    "game_id",
    "team_id",
    "opponent_team_id",
    "is_home",
    "season",
    "target_kickoff_at",
    "feature_version",
    "qb_context_feature_version",
    "availability_feature_version",
    "rest_context_feature_version",
    "travel_context_feature_version",
    "game_venue_feature_version",
    *DIAGNOSTIC_FIELDS,
    *TEAM_CONTEXT_PREDICTORS,
    *UPSTREAM_FINGERPRINT_FIELDS,
    "source_fingerprint",
)


def validate_contract() -> None:
    if len(QB_PREDICTORS) != 6:
        raise ValueError(
            "QB Context predictor contract drifted"
        )

    if len(AVAILABILITY_PREDICTORS) != 9:
        raise ValueError(
            "Availability predictor contract drifted"
        )

    if len(REST_PREDICTORS) != 5:
        raise ValueError(
            "Rest Context predictor contract drifted"
        )

    if len(TEAM_TRAVEL_PREDICTORS) != 3:
        raise ValueError(
            "Team Travel predictor contract drifted"
        )

    if len(TEAM_CONTEXT_PREDICTORS) != 23:
        raise ValueError(
            "Team Game Pregame Context predictor count drifted"
        )

    if len(set(TEAM_CONTEXT_PREDICTORS)) != 23:
        raise ValueError(
            "Duplicate Team Game Pregame Context predictors"
        )