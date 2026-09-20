"""Frozen availability V1 output contract."""

VERSION = "team_game_availability_v1"
PREDICTORS = (
    "listed_player_count",
    "report_status_known_count",
    "report_out_count",
    "report_doubtful_count",
    "report_questionable_count",
    "practice_status_known_count",
    "practice_dnp_count",
    "practice_limited_count",
    "practice_full_count",
)
KEY = ("game_id", "team_id", "feature_version")
PLAYER_KEY = ("game_id", "team_id", "player_id", "feature_version")


def check_options(batch_size, policy):
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError("batch_size must be positive")
    if policy not in {"reject", "week-aligned"}:
        raise ValueError("Unknown modern backfill policy")
