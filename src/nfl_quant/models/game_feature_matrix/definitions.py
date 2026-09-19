"""Explicit predictor, label, and metadata contracts for the shared game matrix."""

from nfl_quant.features.team_game_pregame_pbp.definitions import ROLLING_METRICS, WINDOWS

GAME_MODEL_MATRIX_VERSION = "game_matrix_v1"
SIDES = ("home", "away")
CONTEXT_FIELDS = (
    "history_games_prior",
    "season_games_prior",
    "l3_games",
    "l5_games",
    "season_games",
)
ROLLING_FIELDS = tuple(f"{window}_{metric}" for window in WINDOWS for metric in ROLLING_METRICS)
TEAM_FEATURE_FIELDS = (*CONTEXT_FIELDS, *ROLLING_FIELDS)
MODEL_FEATURE_COLUMNS = (
    "neutral_site",
    "is_postseason",
    *(f"{side}_{field}" for side in SIDES for field in TEAM_FEATURE_FIELDS),
)
MODEL_TARGET_COLUMNS = ("target_home_margin", "target_total_points")
GAME_METADATA_FIELDS = (
    "game_id",
    "season",
    "season_phase",
    "week",
    "kickoff_at",
    "home_team_id",
    "away_team_id",
    "game_status",
)
MODEL_METADATA_COLUMNS = (
    "game_feature_matrix_id",
    *GAME_METADATA_FIELDS,
    "matrix_version",
    "source_feature_version",
    "home_source_fingerprint",
    "away_source_fingerprint",
    "source_max_updated_at",
    "source_fingerprint",
    "created_at",
    "updated_at",
)
MATRIX_FIELDS = tuple(
    field
    for field in (*MODEL_METADATA_COLUMNS, *MODEL_FEATURE_COLUMNS, *MODEL_TARGET_COLUMNS)
    if field not in ("game_feature_matrix_id", "created_at", "updated_at")
)
# Fingerprint all semantic values, including actual predictors, not only upstream hashes.
SEMANTIC_FIELDS = tuple(
    field for field in MATRIX_FIELDS if field not in ("source_max_updated_at", "source_fingerprint")
)
PREGAME_SOURCE_FIELDS = (
    "game_id",
    "team_id",
    "opponent_team_id",
    "is_home",
    "target_kickoff_at",
    "feature_version",
    "source_feature_version",
    *TEAM_FEATURE_FIELDS,
    "source_fingerprint",
    "updated_at",
)

# These two logical names are 64 bytes; PostgreSQL identifiers are limited to 63.
# Public/training contracts retain full names. SQL reads alias physical names back.
_CLOCK_METRIC = "defense_avg_game_clock_seconds_between_plays_allowed"
_CLOCK_STORAGE = "defense_avg_game_clock_secs_between_plays_allowed"
MATRIX_STORAGE_NAMES = {
    f"{side}_season_{_CLOCK_METRIC}": f"{side}_season_{_CLOCK_STORAGE}" for side in SIDES
}
