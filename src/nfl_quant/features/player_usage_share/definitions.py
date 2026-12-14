"""PA-04 share formulas, explicit denominator contract and output schemas."""

from nfl_quant.features.player_game_usage.definitions import IDENTITY_FIELDS, STAT_FIELDS
from nfl_quant.features.player_pregame_rolling.definitions import (
    FEATURE_FIELDS as ROLLING_FEATURE_FIELDS,
)
from nfl_quant.features.player_pregame_rolling.definitions import WINDOW_SIZES

PLAYER_GAME_USAGE_SHARE_VERSION = "player_game_usage_share_v1"
PLAYER_PREGAME_USAGE_SHARE_VERSION = "player_pregame_usage_share_v1"
TEAM_INTEGER_MAX = 2**63 - 1
TEAM_YARDAGE_MIN = -(2**63)
TEAM_TOTAL_FIELDS = (
    "game_id",
    "team_id",
    *STAT_FIELDS,
    "available_at",
    "denominator_source",
    "coverage_complete",
)
SHARE_STATISTICS = {
    "target_share": "targets",
    "reception_share": "receptions",
    "carry_share": "carries",
    "opportunity_share": "opportunities",
    "touch_share": "touches",
    "receiving_yard_share": "receiving_yards",
    "rushing_yard_share": "rushing_yards",
    "scrimmage_yard_share": "scrimmage_yards",
    "receiving_td_share": "receiving_tds",
    "rushing_td_share": "rushing_tds",
    "scrimmage_td_share": "scrimmage_touchdowns",
}
GAME_FEATURE_FIELDS = (
    *IDENTITY_FIELDS,
    "feature_version",
    "source_feature_version",
    "denominator_present",
    "denominator_available_at",
    "denominator_source",
    "denominator_coverage_complete",
    *SHARE_STATISTICS,
)
PREGAME_FEATURE_FIELDS = (
    *ROLLING_FEATURE_FIELDS[:9],
    *(
        field
        for window in WINDOW_SIZES
        for field in (
            f"{window}_games",
            f"{window}_paired_games",
            *(f"{window}_{metric}" for metric in SHARE_STATISTICS),
        )
    ),
)
