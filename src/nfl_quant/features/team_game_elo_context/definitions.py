"""Frozen parameter, source, and output contracts."""

VERSION = "team_game_elo_context_v1"
TEAM_GAME_ELO_CONTEXT_VERSION = VERSION
INITIAL_RATING = 1500.0
ELO_SCALE = 400.0
K_FACTOR = 20.0
HOME_FIELD_ADVANTAGE = 65.0
SEASON_CARRYOVER = 0.75
REPLAY_START_SEASON = 2018
PREDICTORS = ("pregame_elo_rating",)
KEY = ("game_id", "team_id", "feature_version")
GAME_FIELDS = (
    "game_id", "season", "season_phase", "week", "kickoff_at",
    "home_team_id", "away_team_id", "neutral_site", "game_status",
)
RESULT_FIELDS = ("home_score", "away_score")
SOURCE_FIELDS = (*GAME_FIELDS, *RESULT_FIELDS)
FIELDS = (
    "game_id", "team_id", "opponent_team_id", "season", "season_phase", "week",
    "target_kickoff_at", "is_home", "neutral_site", "feature_version",
    *PREDICTORS, "games_prior", "season_games_prior", "source_fingerprint",
)
