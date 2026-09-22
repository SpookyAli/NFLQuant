"""Frozen Venue & Travel Context V1 semantic contract."""

from datetime import UTC, datetime

from nfl_quant.ingestion.hashing import (
    build_source_record_hash,
)

GAME_VENUE_VERSION = "game_venue_context_v1"
TEAM_TRAVEL_VERSION = "team_game_travel_context_v1"

ANCHOR_DERIVATION_METHOD = (
    "unique_non_neutral_home_venue_v1"
)

EARTH_RADIUS_KM = 6371.0088

GAME_VENUE_PREDICTORS = (
    "venue_elevation_m",
    "international_venue_flag",
)

TEAM_TRAVEL_PREDICTORS = (
    "distance_from_home_anchor_km",
    "timezone_shift_from_home_anchor_hours",
    "absolute_timezone_shift_from_home_anchor_hours",
)

GAME_VENUE_KEY = (
    "game_id",
    "feature_version",
)

TEAM_TRAVEL_KEY = (
    "game_id",
    "team_id",
    "feature_version",
)

GAME_VENUE_FIELDS = (
    "game_id",
    "season",
    "target_kickoff_at",
    "feature_version",
    "venue_id",
    *GAME_VENUE_PREDICTORS,
    "venue_source_fingerprint",
    "source_fingerprint",
)

TEAM_TRAVEL_FIELDS = (
    "game_id",
    "team_id",
    "opponent_team_id",
    "is_home",
    "season",
    "target_kickoff_at",
    "feature_version",
    "anchor_venue_id",
    "target_venue_id",
    *TEAM_TRAVEL_PREDICTORS,
    "anchor_source_fingerprint",
    "game_venue_source_fingerprint",
    "source_fingerprint",
)

ANCHOR_FIELDS = (
    "team_id",
    "season",
    "venue_id",
    "derivation_method",
    "home_games_observed",
    "source_fingerprint",
)


def utc(value: datetime) -> datetime:
    """Normalize an aware timestamp to UTC."""

    if (
        not isinstance(value, datetime)
        or value.utcoffset() is None
    ):
        raise ValueError(
            "Venue/travel timestamps must be timezone-aware"
        )

    return value.astimezone(UTC)


def semantic_hash(payload: dict) -> str:
    """Hash semantic evidence, excluding persistence clocks."""

    return build_source_record_hash(payload)