"""PA-01 feature outputs over the existing PP-02/PP-03 seven-stat contract."""

from nfl_quant.ingestion.nflverse.player_stats_contract import STATS as STAT_FIELDS

PLAYER_GAME_USAGE_VERSION = "player_game_usage_v1"
IDENTITY_FIELDS = ("game_id", "player_id", "team_id")
REQUIRED_FIELDS = (*IDENTITY_FIELDS, *STAT_FIELDS)

RATIO_METRICS = {
    "catch_rate": ("receptions", "targets"),
    "yards_per_target": ("receiving_yards", "targets"),
    "yards_per_reception": ("receiving_yards", "receptions"),
    "yards_per_carry": ("rushing_yards", "carries"),
    "yards_per_touch": ("scrimmage_yards", "touches"),
}
METRIC_FIELDS = (
    "opportunities",
    "touches",
    "scrimmage_yards",
    "scrimmage_touchdowns",
    *RATIO_METRICS,
)
FEATURE_FIELDS = (*IDENTITY_FIELDS, "feature_version", *STAT_FIELDS, *METRIC_FIELDS)
