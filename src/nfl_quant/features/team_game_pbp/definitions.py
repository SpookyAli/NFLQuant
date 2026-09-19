"""Version and metric names for completed-game PBP summaries."""

from collections.abc import Sequence

TEAM_GAME_PBP_FEATURE_VERSION = "pbp_v1"

# Both perspectives use the same calculation; defense describes offense allowed.
METRIC_COLUMNS = {
    "plays": ("offense_plays", "defense_plays"),
    "epa_total": ("offense_epa_total", "defense_epa_allowed_total"),
    "epa_per_play": ("offense_epa_per_play", "defense_epa_allowed_per_play"),
    "successes": ("offense_successes", "defense_successes_allowed"),
    "success_rate": ("offense_success_rate", "defense_success_rate_allowed"),
    "explosive_plays": ("offense_explosive_plays", "defense_explosive_plays_allowed"),
    "explosive_rate": ("offense_explosive_rate", "defense_explosive_rate_allowed"),
    "dropbacks": ("offense_dropbacks", "defense_dropbacks_faced"),
    "designed_rushes": ("offense_designed_rushes", "defense_designed_rushes_faced"),
    "dropback_rate": ("offense_dropback_rate", "defense_dropback_rate_faced"),
    "neutral_plays": ("neutral_offense_plays", "neutral_defense_plays"),
    "neutral_dropbacks": ("neutral_dropbacks", "neutral_dropbacks_faced"),
    "neutral_designed_rushes": ("neutral_designed_rushes", "neutral_designed_rushes_faced"),
    "neutral_dropback_rate": ("neutral_dropback_rate", "neutral_dropback_rate_faced"),
    "drives": ("offense_drives", "defense_drives_faced"),
    "plays_per_drive": ("offense_plays_per_drive", "defense_plays_per_drive_allowed"),
    "avg_game_clock_seconds_between_plays": (
        "offense_avg_game_clock_seconds_between_plays",
        "defense_avg_game_clock_seconds_between_plays_allowed",
    ),
}

FEATURE_FIELDS = (
    "game_id",
    "team_id",
    "opponent_team_id",
    "is_home",
    "feature_version",
    *(columns[0] for columns in METRIC_COLUMNS.values()),
    *(columns[1] for columns in METRIC_COLUMNS.values()),
    "source_event_count",
    "source_max_observed_at",
    "source_fingerprint",
)


def normalize_seasons(seasons: Sequence[int]) -> tuple[int, ...]:
    """Deduplicate and sort requested seasons; require at least one season."""

    normalized = tuple(sorted({int(season) for season in seasons}))
    if not normalized:
        raise ValueError("At least one season is required.")
    return normalized


def validate_batch_size(batch_size: int) -> None:
    """Require a positive integer database batch size."""

    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size <= 0:
        raise ValueError("batch_size must be a positive integer.")
