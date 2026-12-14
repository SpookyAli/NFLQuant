"""PA-02 window and output contracts over the accepted PA-01 projections."""

from nfl_quant.features.player_game_usage.definitions import (
    IDENTITY_FIELDS,
    PLAYER_GAME_USAGE_VERSION,
    RATIO_METRICS,
)
from nfl_quant.features.player_game_usage.definitions import (
    REQUIRED_FIELDS as USAGE_REQUIRED_FIELDS,
)

PLAYER_PREGAME_ROLLING_VERSION = "player_pregame_rolling_v1"
SOURCE_FEATURE_VERSION = PLAYER_GAME_USAGE_VERSION
SEASON_PHASES = ("regular", "preseason", "postseason")
HISTORY_FIELDS = (
    *USAGE_REQUIRED_FIELDS,
    "season",
    "season_phase",
    "kickoff_at",
    "completed_at",
    "available_at",
)
CONTEXT_FIELDS = (
    *IDENTITY_FIELDS,
    "season",
    "season_phase",
    "kickoff_at",
    "information_cutoff_at",
)
WINDOW_SIZES = {"l3": 3, "l5": 5, "season": None}
AVERAGE_METRICS = (
    "targets",
    "receptions",
    "carries",
    "opportunities",
    "touches",
    "receiving_yards",
    "rushing_yards",
    "scrimmage_yards",
    "receiving_tds",
    "rushing_tds",
    "scrimmage_touchdowns",
)
WINDOW_METRICS = (*(f"avg_{name}" for name in AVERAGE_METRICS), *RATIO_METRICS)
FEATURE_FIELDS = (
    *IDENTITY_FIELDS,
    "season",
    "season_phase",
    "target_kickoff_at",
    "information_cutoff_at",
    "feature_version",
    "source_feature_version",
    *(
        field
        for window in WINDOW_SIZES
        for field in (f"{window}_games", *(f"{window}_{name}" for name in WINDOW_METRICS))
    ),
)
