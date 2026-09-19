"""Validate and pivot a pregame pair, keeping labels separate from predictors."""

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from math import isfinite
from typing import Any

from nfl_quant.features.team_game_pregame_pbp.definitions import (
    TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
)
from nfl_quant.models.game_feature_matrix.definitions import (
    CONTEXT_FIELDS,
    GAME_METADATA_FIELDS,
    GAME_MODEL_MATRIX_VERSION,
    ROLLING_FIELDS,
    SEMANTIC_FIELDS,
    TEAM_FEATURE_FIELDS,
)


def semantic_fingerprint(values: Mapping[str, Any]) -> str:
    """Hash canonical semantic values; observation/update timestamps are excluded."""

    payload = {field: values[field] for field in SEMANTIC_FIELDS}
    kickoff = payload["kickoff_at"]
    if not isinstance(kickoff, datetime) or kickoff.utcoffset() is None:
        raise ValueError("kickoff_at must be a timezone-aware datetime.")
    payload["kickoff_at"] = kickoff.astimezone(UTC).isoformat()
    # PostgreSQL doubles may originate as integral Python values in pure callers.
    for side in ("home", "away"):
        for field in ROLLING_FIELDS:
            name = f"{side}_{field}"
            if payload[name] is not None:
                payload[name] = float(payload[name]) or 0.0
    return hashlib.sha256(
        json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        ).encode("utf-8")
    ).hexdigest()


def validate_pair(
    game: Mapping[str, Any],
    home: Mapping[str, Any] | None,
    away: Mapping[str, Any] | None,
    pair_count: int,
) -> None:
    """Reject incomplete, extra, stale, or incorrectly oriented pregame rows."""

    context = f"Game {game['game_id']}"
    if (
        game["game_status"] not in ("final", "scheduled")
        or game["kickoff_at"] is None
        or game["home_team_id"] is None
        or game["away_team_id"] is None
        or game["home_team_id"] == game["away_team_id"]
    ):
        raise ValueError(f"{context}: invalid target status, kickoff, or participants.")
    for side, source, team, opponent, is_home in (
        ("home", home, game["home_team_id"], game["away_team_id"], True),
        ("away", away, game["away_team_id"], game["home_team_id"], False),
    ):
        if source is None:
            raise ValueError(f"{context}: missing {side} pregame row; republish pregame features.")
        expected = {
            "game_id": game["game_id"],
            "team_id": team,
            "opponent_team_id": opponent,
            "target_kickoff_at": game["kickoff_at"],
            "feature_version": TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
        }
        for field, value in expected.items():
            if source[field] != value:
                raise ValueError(f"{context}: {side} pregame {field} mismatch; republish pregame.")
        if source["is_home"] is not is_home:
            raise ValueError(f"{context}: {side} pregame is_home mismatch.")
        for field in CONTEXT_FIELDS:
            value = source[field]
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{context}: invalid {side} {field}.")
        for field in ROLLING_FIELDS:
            value = source[field]
            if value is not None and (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not isfinite(value)
            ):
                raise ValueError(f"{context}: invalid {side} {field}.")
    if pair_count != 2:
        raise ValueError(f"{context}: expected exactly two pregame rows, got {pair_count}.")
    if home["source_feature_version"] != away["source_feature_version"]:
        raise ValueError(f"{context}: pregame source_feature_version mismatch.")


def build_matrix_row(
    game: Mapping[str, Any],
    home: Mapping[str, Any] | None,
    away: Mapping[str, Any] | None,
    result: Mapping[str, Any] | None,
    pair_count: int = 2,
) -> dict[str, Any]:
    """Build a lossless game-level pivot and final-only scoring labels."""

    validate_pair(game, home, away, pair_count)
    row = {field: game[field] for field in GAME_METADATA_FIELDS}
    row.update(
        {
            "matrix_version": GAME_MODEL_MATRIX_VERSION,
            "source_feature_version": TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
            "neutral_site": game["neutral_site"],
            "is_postseason": game["season_phase"] == "postseason",
            "target_home_margin": None,
            "target_total_points": None,
            "home_source_fingerprint": home["source_fingerprint"],
            "away_source_fingerprint": away["source_fingerprint"],
            "source_max_updated_at": max(home["updated_at"], away["updated_at"]),
        }
    )
    for side, source in (("home", home), ("away", away)):
        row.update({f"{side}_{field}": source[field] for field in TEAM_FEATURE_FIELDS})
    if game["game_status"] == "final":
        if result is None or result["game_id"] != game["game_id"]:
            raise ValueError(
                f"Game {game['game_id']}: final game requires matching core.game_result."
            )
        for field in ("home_score", "away_score"):
            value = result[field]
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"Game {game['game_id']}: invalid result {field}.")
        row["target_home_margin"] = result["home_score"] - result["away_score"]
        row["target_total_points"] = result["home_score"] + result["away_score"]
    row["source_fingerprint"] = semantic_fingerprint(row)
    return row
