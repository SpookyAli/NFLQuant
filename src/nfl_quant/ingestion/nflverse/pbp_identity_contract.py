"""Reviewed top-level GSIS reference surfaces; independent of PBP ingestion/hashing."""

import re

VERSION = "nflverse_pbp_player_identifier_surface_v1"
EVENT_FIELDS = (
    "passer_player_id",
    "receiver_player_id",
    "rusher_player_id",
    "lateral_receiver_player_id",
    "lateral_rusher_player_id",
    "solo_tackle_1_player_id",
    "solo_tackle_2_player_id",
    "assist_tackle_1_player_id",
    "assist_tackle_2_player_id",
    "assist_tackle_3_player_id",
    "assist_tackle_4_player_id",
    "tackle_with_assist_1_player_id",
    "tackle_with_assist_2_player_id",
    "tackle_for_loss_1_player_id",
    "tackle_for_loss_2_player_id",
    "qb_hit_1_player_id",
    "qb_hit_2_player_id",
    "sack_player_id",
    "half_sack_1_player_id",
    "half_sack_2_player_id",
    "pass_defense_1_player_id",
    "pass_defense_2_player_id",
    "interception_player_id",
    "lateral_interception_player_id",
    "lateral_sack_player_id",
    "safety_player_id",
    "kicker_player_id",
    "punter_player_id",
    "kickoff_returner_player_id",
    "punt_returner_player_id",
    "lateral_kickoff_returner_player_id",
    "lateral_punt_returner_player_id",
    "own_kickoff_recovery_player_id",
    "blocked_player_id",
    "forced_fumble_player_1_player_id",
    "forced_fumble_player_2_player_id",
    "fumbled_1_player_id",
    "fumbled_2_player_id",
    "fumble_recovery_1_player_id",
    "fumble_recovery_2_player_id",
    "td_player_id",
    "penalty_player_id",
)
DERIVED_FIELDS = ("passer_id", "receiver_id", "rusher_id", "fantasy_id", "fantasy_player_id", "id")
FIELDS = EVENT_FIELDS + DERIVED_FIELDS
EXCLUSIONS = frozenset(
    (
        "game_id",
        "old_game_id",
        "play_id",
        "drive_play_id_started",
        "drive_play_id_ended",
        "stadium_id",
        "nfl_api_id",
    )
)
MISSING = object()


def value_state(value=MISSING):
    if value is MISSING:
        return "MISSING"
    if value is None:
        return "NULL"
    if isinstance(value, (dict, list)):
        return "UNSUPPORTED_COMPLEX_VALUE"
    if not isinstance(value, str):
        return "INVALID_TYPE"
    if value == "":
        return "EMPTY"
    if re.fullmatch(r"00-[0-9]{7}", value):
        return "STANDARD_GSIS"
    return "LEGACY_OR_NONSTANDARD_IDENTIFIER"


def unexpected_identity_key(key):
    """Detection only; unknown names never become authorized registry entries."""
    if key in FIELDS or key in EXCLUSIONS:
        return False
    lowered = key.lower()
    if lowered.endswith(("_name", "_team", "_position")):
        return False
    return (
        any(part in lowered for part in ("player", "gsis", "espn"))
        or lowered.endswith("_id")
        or lowered == "id"
    )
