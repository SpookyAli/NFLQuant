"""Completed-game summaries; not safe predictors of the game being summarized."""

from nfl_quant.features.team_game_pbp.definitions import TEAM_GAME_PBP_FEATURE_VERSION
from nfl_quant.features.team_game_pbp.publisher import (
    TeamGamePbpPublicationResult,
    publish_team_game_pbp_features,
)

__all__ = [
    "TEAM_GAME_PBP_FEATURE_VERSION",
    "TeamGamePbpPublicationResult",
    "publish_team_game_pbp_features",
]
