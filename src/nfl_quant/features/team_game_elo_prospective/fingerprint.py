"""Prospective semantic identity and strictly prior final-history chain."""

from datetime import datetime
from numbers import Integral, Real

from nfl_quant.features.team_game_elo_context.fingerprint import utc as utc
from nfl_quant.features.team_game_elo_prospective.definitions import (
    ELO_SCALE,
    FIELDS,
    HISTORICAL_ELO_VERSION,
    HOME_FIELD_ADVANTAGE,
    INITIAL_RATING,
    K_FACTOR,
    REPLAY_START_SEASON,
    SEASON_CARRYOVER,
    SOURCE_FIELDS,
    VERSION,
)
from nfl_quant.ingestion.hashing import build_source_record_hash


def _scalar(value):
    if isinstance(value, datetime):
        return utc(value)
    if isinstance(value, bool):
        return value
    if isinstance(value, Integral):
        return int(value)
    if isinstance(value, Real):
        return float(value)
    return value


def parameter_contract():
    return dict(
        feature_version=VERSION,
        historical_elo_version=HISTORICAL_ELO_VERSION,
        initial_rating=INITIAL_RATING,
        elo_scale=ELO_SCALE,
        k_factor=K_FACTOR,
        home_field_advantage=HOME_FIELD_ADVANTAGE,
        season_carryover=SEASON_CARRYOVER,
        replay_start_season=REPLAY_START_SEASON,
        season_policy="canonical_season_order_with_strict_kickoff_compatibility",
        history_cutoff_policy="strict_prior_final_kickoff",
        scheduled_update_policy="never_update",
        same_kickoff_policy="combined_participant_integrity_then_capture_before_final_updates",
        annual_transition_policy="every_known_team_every_annual_transition",
    )


def initial_history_hash():
    return build_source_record_hash(parameter_contract())


def transition_fingerprint(history_hash, season):
    return build_source_record_hash({"prior": history_hash, "entering_season": int(season)})


def extend_history(history_hash, game):
    if game["game_status"] != "final" or game["season_phase"] not in ("regular", "postseason"):
        raise ValueError("Only eligible finals extend prospective history")
    return build_source_record_hash(
        {
            "prior": history_hash,
            "game": {field: _scalar(game[field]) for field in SOURCE_FIELDS},
        }
    )


def source_fingerprint(row, history_hash):
    # Scheduled status and canonical participants are explicit semantic inputs,
    # reconstructed from the validated team-perspective row without target results.
    home = row["team_id"] if row["is_home"] else row["opponent_team_id"]
    away = row["opponent_team_id"] if row["is_home"] else row["team_id"]
    return build_source_record_hash(
        {
            "contract": parameter_contract(),
            "prior_history": history_hash,
            "target": {
                "game_id": _scalar(row["game_id"]),
                "game_status": "scheduled",
                "season": _scalar(row["season"]),
                "season_phase": row["season_phase"],
                "week": _scalar(row["week"]),
                "kickoff_at": utc(row["target_kickoff_at"]),
                "home_team_id": _scalar(home),
                "away_team_id": _scalar(away),
                "neutral_site": row["neutral_site"],
            },
            "row": {
                field: _scalar(row[field]) for field in FIELDS if field != "source_fingerprint"
            },
        }
    )
