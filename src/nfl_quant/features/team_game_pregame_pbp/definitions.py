"""Version and explicit numerator/denominator definitions for rolling PBP features."""

TEAM_GAME_PREGAME_PBP_FEATURE_VERSION = "pregame_pbp_v1"
WINDOWS = ("l3", "l5", "season")

# An empty denominator tuple means number of games, not number of plays.
RATIO_METRICS = {
    "offense_epa_per_play": ("offense_epa_total", ("offense_plays",)),
    "offense_success_rate": ("offense_successes", ("offense_plays",)),
    "offense_explosive_rate": ("offense_explosive_plays", ("offense_plays",)),
    "offense_dropback_rate": (
        "offense_dropbacks",
        ("offense_dropbacks", "offense_designed_rushes"),
    ),
    "neutral_dropback_rate": (
        "neutral_dropbacks",
        ("neutral_dropbacks", "neutral_designed_rushes"),
    ),
    "offense_plays_per_drive": ("offense_plays", ("offense_drives",)),
    "offense_plays_per_game": ("offense_plays", ()),
    "offense_drives_per_game": ("offense_drives", ()),
    "defense_epa_allowed_per_play": ("defense_epa_allowed_total", ("defense_plays",)),
    "defense_success_rate_allowed": ("defense_successes_allowed", ("defense_plays",)),
    "defense_explosive_rate_allowed": ("defense_explosive_plays_allowed", ("defense_plays",)),
    "defense_dropback_rate_faced": (
        "defense_dropbacks_faced",
        ("defense_dropbacks_faced", "defense_designed_rushes_faced"),
    ),
    "neutral_dropback_rate_faced": (
        "neutral_dropbacks_faced",
        ("neutral_dropbacks_faced", "neutral_designed_rushes_faced"),
    ),
    "defense_plays_per_drive_allowed": ("defense_plays", ("defense_drives_faced",)),
    "defense_plays_per_game": ("defense_plays", ()),
    "defense_drives_faced_per_game": ("defense_drives_faced", ()),
}
CLOCK_METRICS = (
    "offense_avg_game_clock_seconds_between_plays",
    "defense_avg_game_clock_seconds_between_plays_allowed",
)
ROLLING_METRICS = (*RATIO_METRICS, *CLOCK_METRICS)
SOURCE_VALUE_FIELDS = tuple(
    sorted(
        {
            field
            for numerator, denominators in RATIO_METRICS.values()
            for field in (numerator, *denominators)
        }
        | set(CLOCK_METRICS)
    )
)
EPA_FIELDS = ("offense_epa_total", "defense_epa_allowed_total")
SOURCE_COUNT_FIELDS = tuple(
    field for field in SOURCE_VALUE_FIELDS if field not in (*EPA_FIELDS, *CLOCK_METRICS)
)
FEATURE_FIELDS = (
    "game_id",
    "team_id",
    "opponent_team_id",
    "is_home",
    "target_kickoff_at",
    "feature_version",
    "source_feature_version",
    "history_games_prior",
    "season_games_prior",
    *(f"{window}_games" for window in WINDOWS),
    *(f"{window}_{metric}" for window in WINDOWS for metric in ROLLING_METRICS),
    "source_history_rows",
    "source_max_updated_at",
    "source_fingerprint",
)
