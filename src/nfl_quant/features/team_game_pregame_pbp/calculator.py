"""Pure pregame windows with strict kickoff cutoffs and weighted feature rates.

This is game-order PIT safety, not proof of historical source-revision availability.
Target results, scores, and labels are not calculation inputs.
"""

import hashlib
import json
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from math import fsum, isfinite
from typing import Any

from nfl_quant.features.team_game_pbp.definitions import TEAM_GAME_PBP_FEATURE_VERSION
from nfl_quant.features.team_game_pregame_pbp.definitions import (
    CLOCK_METRICS,
    EPA_FIELDS,
    RATIO_METRICS,
    SOURCE_COUNT_FIELDS,
    TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
)


@dataclass(frozen=True, slots=True)
class TeamHistory:
    """Ordered history with separate kickoff keys for a strictly-less-than bisect."""

    rows: tuple[Mapping[str, Any], ...]
    kickoffs: tuple[datetime, ...]


def validate_source_row(row: Mapping[str, Any]) -> None:
    """Reject inconsistent foundation counts/EPA rather than silently imputing them."""

    context = f"Source game {row['game_id']}, team {row['team_id']}"
    if (
        row["team_id"] is None
        or row["opponent_team_id"] is None
        or (row["team_id"] == row["opponent_team_id"])
    ):
        raise ValueError(f"{context}: source participants must be distinct and non-null.")
    for field in SOURCE_COUNT_FIELDS:
        value = row[field]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{context}: {field} must be a nonnegative integer.")
    for field in (*EPA_FIELDS, *CLOCK_METRICS):
        value = row[field]
        if value is not None and (not isinstance(value, (int, float)) or not isfinite(value)):
            raise ValueError(f"{context}: {field} must be finite or null.")
    for plays, epa in (
        ("offense_plays", "offense_epa_total"),
        ("defense_plays", "defense_epa_allowed_total"),
    ):
        if row[plays] > 0 and row[epa] is None:
            raise ValueError(f"{context}: positive {plays} with null {epa}.")
        if row[plays] == 0 and row[epa] is not None:
            raise ValueError(f"{context}: zero {plays} requires null {epa}.")
    for count, plays in (
        ("offense_successes", "offense_plays"),
        ("offense_explosive_plays", "offense_plays"),
        ("defense_successes_allowed", "defense_plays"),
        ("defense_explosive_plays_allowed", "defense_plays"),
    ):
        if row[count] > row[plays]:
            raise ValueError(f"{context}: {count} exceeds {plays}.")


def build_history_index(rows: Sequence[Mapping[str, Any]]) -> dict[int, TeamHistory]:
    """Index only final, version-matching source games by kickoff and game ID."""

    grouped = defaultdict(list)
    identities = set()
    for row in rows:
        if (
            row["feature_version"] != TEAM_GAME_PBP_FEATURE_VERSION
            or row["game_status"] != "final"
            or row["kickoff_at"] is None
        ):
            continue
        validate_source_row(row)
        identity = (row["game_id"], row["team_id"])
        if identity in identities:
            raise ValueError(f"Duplicate source team-game: {identity}")
        identities.add(identity)
        grouped[row["team_id"]].append(row)
    result = {}
    for team_id, history in grouped.items():
        ordered = tuple(sorted(history, key=lambda row: (row["kickoff_at"], row["game_id"])))
        result[team_id] = TeamHistory(ordered, tuple(row["kickoff_at"] for row in ordered))
    return result


def aggregate_window(history: Sequence[Mapping[str, Any]]) -> dict[str, float | None]:
    """Aggregate totals over totals; clock means alone are intentionally unweighted."""

    for row in history:
        validate_source_row(row)
    values = {}
    for metric, (numerator, denominator_fields) in RATIO_METRICS.items():
        total = fsum(row[numerator] for row in history if row[numerator] is not None)
        denominator = (
            sum(row[field] for row in history for field in denominator_fields)
            if denominator_fields
            else len(history)
        )
        values[metric] = total / denominator if denominator else None
    for metric in CLOCK_METRICS:
        means = [row[metric] for row in history if row[metric] is not None]
        values[metric] = fsum(means) / len(means) if means else None
    return values


def select_history_windows(
    target: Mapping[str, Any], team_id: int, histories: Mapping[int, TeamHistory]
) -> tuple[list[Mapping[str, Any]], dict[str, list[Mapping[str, Any]]]]:
    """Exclude equal/later kickoffs and the target ID, even if supplied with stale metadata."""

    history = histories.get(team_id, TeamHistory((), ()))
    cutoff = bisect_left(history.kickoffs, target["kickoff_at"])
    prior = [row for row in history.rows[:cutoff] if row["game_id"] != target["game_id"]]
    season = [row for row in prior if row["season"] == target["season"]]
    return prior, {"l3": prior[-3:], "l5": prior[-5:], "season": season}


def calculate_target_features(
    target: Mapping[str, Any], histories: Mapping[int, TeamHistory]
) -> list[dict[str, Any]]:
    """Return exactly home/away rows, including cold starts, for a valid target."""

    home, away = target["home_team_id"], target["away_team_id"]
    if (
        target["game_status"] not in ("final", "scheduled")
        or target["kickoff_at"] is None
        or home is None
        or away is None
        or home == away
    ):
        raise ValueError(
            f"Invalid target game {target['game_id']}: status, kickoff, or participants."
        )
    rows = []
    for team, opponent, is_home in ((home, away, True), (away, home, False)):
        prior, windows = select_history_windows(target, team, histories)
        # One team has at most one source row per game/version. The union is
        # deduplicated by game ID, never by a database-generated row identity.
        union = {row["game_id"]: row for row in (*windows["l5"], *windows["season"])}
        sources = sorted(union.values(), key=lambda row: (row["kickoff_at"], row["game_id"]))
        representation = [[row["game_id"], row["source_fingerprint"]] for row in sources]
        row = {
            "game_id": target["game_id"],
            "team_id": team,
            "opponent_team_id": opponent,
            "is_home": is_home,
            "target_kickoff_at": target["kickoff_at"],
            "feature_version": TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
            "source_feature_version": TEAM_GAME_PBP_FEATURE_VERSION,
            "history_games_prior": len(prior),
            "season_games_prior": len(windows["season"]),
            "source_history_rows": len(sources),
            "source_max_updated_at": max(
                (source["updated_at"] for source in sources), default=None
            ),
            "source_fingerprint": hashlib.sha256(
                json.dumps(representation, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
            ).hexdigest(),
        }
        for window, history in windows.items():
            row[f"{window}_games"] = len(history)
            row.update(
                {f"{window}_{metric}": value for metric, value in aggregate_window(history).items()}
            )
        rows.append(row)
    return rows
