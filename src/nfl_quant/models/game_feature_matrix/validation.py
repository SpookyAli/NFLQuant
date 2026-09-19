"""Independent field-by-field matrix validation, without calling the row builder."""

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from nfl_quant.features.team_game_pregame_pbp.definitions import (
    TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
)
from nfl_quant.models.game_feature_matrix.builder import semantic_fingerprint
from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_METADATA_FIELDS,
    GAME_MODEL_MATRIX_VERSION,
    TEAM_FEATURE_FIELDS,
)


def validate_matrix(
    sources: Sequence[Mapping[str, Any]], stored: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Check grain, metadata, source pairs, every copied value, labels, and provenance.

    Source comparisons and label arithmetic are independent of build_matrix_row.
    Only the canonical hash serialization contract is shared.
    """

    violations = []

    def report(game_id, message):
        violations.append({"game_id": game_id, "violation": message})

    def compare(game_id, row, field, expected):
        if field not in row or row[field] != expected:
            report(game_id, f"{field} mismatch")

    counts = Counter((row["game_id"], row["matrix_version"]) for row in stored)
    for (game_id, version), count in counts.items():
        if count != 1:
            report(game_id, f"duplicate matrix identity for {version}: {count} rows")
    by_game = {row["game_id"]: row for row in stored}
    target_ids = {source["game"]["game_id"] for source in sources}
    for game_id in by_game.keys() - target_ids:
        report(game_id, "unexpected matrix target")
    source_ids = set()
    for source in sources:
        game = source["game"]
        game_id = game["game_id"]
        if game_id in source_ids:
            report(game_id, "duplicate source target")
        source_ids.add(game_id)
        row = by_game.get(game_id)
        if row is None:
            report(game_id, "missing matrix row")
            continue
        if game["home_team_id"] == game["away_team_id"] or any(
            game[field] is None for field in ("home_team_id", "away_team_id", "kickoff_at")
        ):
            report(game_id, "invalid canonical target participants/kickoff")
        for field in GAME_METADATA_FIELDS:
            compare(game_id, row, field, game[field])
        compare(game_id, row, "matrix_version", GAME_MODEL_MATRIX_VERSION)
        compare(game_id, row, "source_feature_version", TEAM_GAME_PREGAME_PBP_FEATURE_VERSION)
        compare(game_id, row, "neutral_site", game["neutral_site"])
        compare(game_id, row, "is_postseason", game["season_phase"] == "postseason")
        if source["pair_count"] != 2:
            report(game_id, "expected exactly two source pregame rows")
        for side, opponent in (("home", "away"), ("away", "home")):
            pregame = source[side]
            if pregame is None:
                report(game_id, f"missing {side} pregame row")
                continue
            expected_pair = {
                "game_id": game_id,
                "team_id": game[f"{side}_team_id"],
                "opponent_team_id": game[f"{opponent}_team_id"],
                "target_kickoff_at": game["kickoff_at"],
                "feature_version": TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
            }
            for field, expected in expected_pair.items():
                if pregame[field] != expected:
                    report(game_id, f"{side} pregame {field} mismatch")
            if pregame["is_home"] is not (side == "home"):
                report(game_id, f"{side} pregame is_home mismatch")
            for field in TEAM_FEATURE_FIELDS:
                compare(game_id, row, f"{side}_{field}", pregame[field])
            compare(game_id, row, f"{side}_source_fingerprint", pregame["source_fingerprint"])
        if source["home"] is not None and source["away"] is not None:
            home, away = source["home"], source["away"]
            if home["source_feature_version"] != away["source_feature_version"]:
                report(game_id, "home/away source_feature_version mismatch")
            compare(
                game_id, row, "source_max_updated_at", max(home["updated_at"], away["updated_at"])
            )
        if game["game_status"] == "final":
            result = source["result"]
            if (
                result is None
                or result["game_id"] != game_id
                or any(result[field] is None for field in ("home_score", "away_score"))
            ):
                report(game_id, "missing or invalid final result")
            else:
                compare(
                    game_id, row, "target_home_margin", result["home_score"] - result["away_score"]
                )
                compare(
                    game_id, row, "target_total_points", result["home_score"] + result["away_score"]
                )
        elif game["game_status"] == "scheduled":
            compare(game_id, row, "target_home_margin", None)
            compare(game_id, row, "target_total_points", None)
        else:
            report(game_id, "unsupported target status")
        try:
            compare(game_id, row, "source_fingerprint", semantic_fingerprint(row))
        except KeyError, ValueError, TypeError:
            report(game_id, "invalid semantic fingerprint inputs")
    return violations
