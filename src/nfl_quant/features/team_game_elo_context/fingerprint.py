"""Semantic history chain, excluding persistence clocks."""

from datetime import UTC, datetime
from numbers import Integral, Real

from nfl_quant.features.team_game_elo_context.definitions import (
    ELO_SCALE,
    FIELDS,
    HOME_FIELD_ADVANTAGE,
    INITIAL_RATING,
    K_FACTOR,
    REPLAY_START_SEASON,
    SEASON_CARRYOVER,
    SOURCE_FIELDS,
    VERSION,
)
from nfl_quant.ingestion.hashing import build_source_record_hash


def utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Elo requires timezone-aware kickoff timestamps")
    return value.astimezone(UTC)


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
        feature_version=VERSION, initial_rating=INITIAL_RATING, elo_scale=ELO_SCALE,
        k_factor=K_FACTOR, home_field_advantage=HOME_FIELD_ADVANTAGE,
        season_carryover=SEASON_CARRYOVER, replay_start_season=REPLAY_START_SEASON,
        season_policy="every_known_team_every_annual_transition",
        kickoff_policy="capture_entire_batch_before_updates",
    )


def initial_history_hash():
    return build_source_record_hash(parameter_contract())


def transition_fingerprint(history_hash, season):
    return build_source_record_hash({"prior": history_hash, "entering_season": int(season)})


def extend_history(history_hash, game):
    return build_source_record_hash({
        "prior": history_hash,
        "game": {field: _scalar(game[field]) for field in SOURCE_FIELDS},
    })


def source_fingerprint(row, history_hash):
    return build_source_record_hash({
        "contract": parameter_contract(), "prior_history": history_hash,
        "row": {field: _scalar(row[field]) for field in FIELDS if field != "source_fingerprint"},
    })
