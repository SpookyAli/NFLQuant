"""Lossless V1 pivot extended with twelve published QB values."""

from datetime import UTC, datetime
from math import isfinite

from nfl_quant.features.team_game_qb_context.definitions import (
    PREDICTIVE_FEATURE_COLUMNS,
    QB_CONTEXT_VERSION,
)
from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.models.game_feature_matrix.builder import build_matrix_row as build_v1_row
from nfl_quant.models.game_feature_matrix.definitions import ROLLING_FIELDS
from nfl_quant.models.game_feature_matrix_v2.definitions import (
    GAME_MODEL_MATRIX_V2_VERSION,
    SEMANTIC_FIELDS_V2,
)


def semantic_fingerprint(row):
    payload = {f: row[f] for f in SEMANTIC_FIELDS_V2}
    payload["kickoff_at"] = row["kickoff_at"].astimezone(UTC).isoformat()
    for side in ("home", "away"):
        for field in (*ROLLING_FIELDS, "qb1_season_share_prior"):
            name = f"{side}_{field}"
            if payload[name] is not None:
                payload[name] = float(payload[name]) or 0.0
    return build_source_record_hash(payload)


def validate_qb_value(field, value):
    if value is None:
        if field == "team_qb1_changes_season_prior":
            raise ValueError(f"Required QB value {field} is null")
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"Invalid numeric QB value {field}")
    if field == "qb1_season_share_prior":
        valid = 0 <= value <= 1
    else:
        valid = isinstance(value, int) and value >= 0
        if field == "qb1_changed_from_previous_game":
            valid = valid and value in (0, 1)
    if not valid:
        raise ValueError(f"Invalid QB range/type for {field}")


def build_matrix_row(game, home, away, result, home_qb, away_qb, pair_count=2, qb_pair_count=2):
    row = build_v1_row(game, home, away, result, pair_count)
    if qb_pair_count != 2:
        raise ValueError("Expected exactly two QB context rows")
    for side, other, source in (("home", "away", home_qb), ("away", "home", away_qb)):
        if source is None:
            raise ValueError(f"Missing {side} QB context row")
        expected = {
            "game_id": game["game_id"],
            "team_id": game[f"{side}_team_id"],
            "opponent_team_id": game[f"{other}_team_id"],
            "target_kickoff_at": game["kickoff_at"],
            "feature_version": QB_CONTEXT_VERSION,
        }
        for field, value in expected.items():
            if source[field] != value:
                raise ValueError(f"{side} QB {field} mismatch")
        if source["is_home"] is not (side == "home"):
            raise ValueError(f"{side} QB is_home mismatch")
        if source["qb1_resolution_status"] not in ("resolved", "missing", "ambiguous"):
            raise ValueError(f"Invalid {side} QB resolution status")
        for field in PREDICTIVE_FEATURE_COLUMNS:
            validate_qb_value(field, source[field])
            row[f"{side}_{field}"] = source[field]
        if not isinstance(source["source_fingerprint"], str) or not source["source_fingerprint"]:
            raise ValueError(f"Missing {side} QB source fingerprint")
        row[f"{side}_qb_source_fingerprint"] = source["source_fingerprint"]
    for source in (home, away, home_qb, away_qb):
        stamp = source["updated_at"]
        if not isinstance(stamp, datetime) or stamp.utcoffset() is None:
            raise ValueError("Source updated_at must be timezone-aware")
    row.update(
        matrix_version=GAME_MODEL_MATRIX_V2_VERSION,
        qb_context_feature_version=QB_CONTEXT_VERSION,
        qb_source_max_updated_at=max(home_qb["updated_at"], away_qb["updated_at"]),
    )
    row["source_max_updated_at"] = max(
        row["source_max_updated_at"], row["qb_source_max_updated_at"]
    )
    row["source_fingerprint"] = semantic_fingerprint(row)
    return row
