"""Frozen Rest Context V1 fields and semantic serialization."""

from datetime import UTC, datetime

from nfl_quant.ingestion.hashing import build_source_record_hash

VERSION = "team_game_rest_context_v1"
PREDICTORS = (
    "rest_hours_since_previous_kickoff",
    "short_rest_flag",
    "extended_rest_flag",
    "games_in_prior_14_days",
    "games_in_prior_21_days",
)
KEY = ("game_id", "team_id", "feature_version")
FIELDS = (
    "game_id",
    "team_id",
    "opponent_team_id",
    "is_home",
    "season",
    "target_kickoff_at",
    "feature_version",
    "previous_game_id",
    "previous_kickoff_at",
    *PREDICTORS,
    "source_fingerprint",
)
SOURCE_FIELDS = (
    "game_id",
    "season",
    "season_phase",
    "game_status",
    "kickoff_at",
    "home_team_id",
    "away_team_id",
)


def utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Rest chronology requires timezone-aware kickoff timestamps")
    return value.astimezone(UTC)


def semantic_fields(row):
    return {
        k: utc(row[k]) if isinstance(row[k], datetime) else row[k]
        for k in FIELDS
        if k != "source_fingerprint"
    }


def source_fingerprint(row, prior14, prior21):
    """Hash selected semantic evidence; never database modification/observation clocks."""

    def evidence(games):
        return [
            [g["game_id"], utc(g["kickoff_at"])]
            for g in sorted(games, key=lambda g: (utc(g["kickoff_at"]), g["game_id"]))
        ]

    return build_source_record_hash(
        {
            "row": semantic_fields(row),
            "prior_14_days": evidence(prior14),
            "prior_21_days": evidence(prior21),
        }
    )
