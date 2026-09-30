"""Prospective identities with historically owned, frozen Elo parameters."""

from nfl_quant.features.team_game_elo_context.definitions import (
    ELO_SCALE as ELO_SCALE,
)
from nfl_quant.features.team_game_elo_context.definitions import (
    HOME_FIELD_ADVANTAGE as HOME_FIELD_ADVANTAGE,
)
from nfl_quant.features.team_game_elo_context.definitions import (
    INITIAL_RATING as INITIAL_RATING,
)
from nfl_quant.features.team_game_elo_context.definitions import (
    K_FACTOR as K_FACTOR,
)
from nfl_quant.features.team_game_elo_context.definitions import (
    REPLAY_START_SEASON as REPLAY_START_SEASON,
)
from nfl_quant.features.team_game_elo_context.definitions import (
    SEASON_CARRYOVER as SEASON_CARRYOVER,
)
from nfl_quant.features.team_game_elo_context.definitions import VERSION as _HISTORICAL_VERSION

HISTORICAL_ELO_VERSION = _HISTORICAL_VERSION
VERSION = "team_game_elo_prospective_v1"
TEAM_GAME_ELO_PROSPECTIVE_VERSION = VERSION
PREDICTORS = ("pregame_elo_rating",)
KEY = ("game_id", "team_id", "feature_version")
GAME_FIELDS = (
    "game_id",
    "season",
    "season_phase",
    "week",
    "kickoff_at",
    "home_team_id",
    "away_team_id",
    "neutral_site",
    "game_status",
)
RESULT_FIELDS = ("home_score", "away_score")
SOURCE_FIELDS = (*GAME_FIELDS, *RESULT_FIELDS)
FIELDS = (
    "game_id",
    "team_id",
    "opponent_team_id",
    "season",
    "season_phase",
    "week",
    "target_kickoff_at",
    "is_home",
    "neutral_site",
    "feature_version",
    *PREDICTORS,
    "games_prior",
    "season_games_prior",
    "source_fingerprint",
)
