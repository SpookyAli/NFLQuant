"""Pure completed-game features derived from canonical source EPA.

Success is NFLQuant's definition EPA > 0, not an imported success flag.
Clock intervals measure game-clock seconds, not wall-clock time.
These summaries must not be used to predict the same game.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from math import fsum
from typing import Any

from nfl_quant.features.team_game_pbp.definitions import (
    METRIC_COLUMNS,
    TEAM_GAME_PBP_FEATURE_VERSION,
)


def is_eligible_play(event: Mapping[str, Any]) -> bool:
    """Only non-deleted pass/run events with both teams and EPA are eligible."""

    return (
        event["is_deleted"] is False
        and event["possession_team_id"] is not None
        and event["defense_team_id"] is not None
        and event["play_type"] in ("pass", "run")
        and event["epa"] is not None
    )


def is_explosive(event: Mapping[str, Any]) -> bool:
    """Pass gains of 20+ or run gains of 10+ are explosive."""

    yards = event["yards_gained"]
    return yards is not None and (
        (event["play_type"] == "pass" and yards >= 20)
        or (event["play_type"] == "run" and yards >= 10)
    )


def is_designed_rush(event: Mapping[str, Any]) -> bool:
    """Scrambles are excluded from designed runs, including when dropbacks."""

    return event["play_type"] == "run" and event["qb_scramble"] is not True


def is_neutral(event: Mapping[str, Any]) -> bool:
    """Neutral means quarter <= 3 and offensive score differential in [-7, 7]."""

    score = event["score_differential"]
    return event["quarter"] <= 3 and score is not None and -7 <= score <= 7


def ratio(numerator: int | float, denominator: int) -> float | None:
    """An empty denominator has no defined rate."""

    return numerator / denominator if denominator else None


def average_clock_interval(events: Sequence[Mapping[str, Any]]) -> float | None:
    """Average nonnegative same-drive, same-quarter consecutive eligible intervals."""

    ordered = sorted(events, key=lambda event: event["event_sequence"])
    deltas = []
    for previous, current in zip(ordered, ordered[1:], strict=False):
        previous_clock = previous["quarter_seconds_remaining"]
        current_clock = current["quarter_seconds_remaining"]
        if (
            previous["drive_number"] is not None
            and previous["drive_number"] == current["drive_number"]
            and previous["quarter"] == current["quarter"]
            and previous_clock is not None
            and current_clock is not None
            and previous_clock >= current_clock
        ):
            deltas.append(previous_clock - current_clock)
    return ratio(sum(deltas), len(deltas))


def calculate_metrics(events: Sequence[Mapping[str, Any]]) -> dict[str, int | float | None]:
    """Calculate a single perspective from already eligible offensive events."""

    plays = len(events)
    epa_total = fsum(event["epa"] for event in events) if plays else None
    successes = sum(event["epa"] > 0 for event in events)
    explosives = sum(is_explosive(event) for event in events)
    dropbacks = sum(event["qb_dropback"] is True for event in events)
    rushes = sum(is_designed_rush(event) for event in events)
    neutral = [event for event in events if is_neutral(event)]
    neutral_dropbacks = sum(event["qb_dropback"] is True for event in neutral)
    neutral_rushes = sum(is_designed_rush(event) for event in neutral)
    drives = len({event["drive_number"] for event in events if event["drive_number"] is not None})
    return {
        "plays": plays,
        "epa_total": epa_total,
        "epa_per_play": epa_total / plays if plays else None,
        "successes": successes,
        "success_rate": ratio(successes, plays),
        "explosive_plays": explosives,
        "explosive_rate": ratio(explosives, plays),
        "dropbacks": dropbacks,
        "designed_rushes": rushes,
        "dropback_rate": ratio(dropbacks, dropbacks + rushes),
        "neutral_plays": len(neutral),
        "neutral_dropbacks": neutral_dropbacks,
        "neutral_designed_rushes": neutral_rushes,
        "neutral_dropback_rate": ratio(neutral_dropbacks, neutral_dropbacks + neutral_rushes),
        "drives": drives,
        "plays_per_drive": ratio(plays, drives),
        "avg_game_clock_seconds_between_plays": average_clock_interval(events),
    }


def calculate_game_features(events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Return home/away rows for one nonempty game's complete current event set.

    All non-null participants are validated, even for excluded events. Null teams
    on structural events are valid. Empty games cannot supply observed provenance.
    """

    if not events:
        raise ValueError("Cannot calculate game features without source events.")
    ordered = sorted(events, key=lambda event: event["event_sequence"])
    first = ordered[0]
    game_id, home, away = first["game_id"], first["home_team_id"], first["away_team_id"]
    if home is None or away is None or home == away:
        raise ValueError(f"Game {game_id}: home and away teams must be distinct and non-null.")
    sequences = set()
    for event in ordered:
        context = f"Game {game_id}, event {event['event_sequence']}"
        if (event["game_id"], event["home_team_id"], event["away_team_id"], event["season"]) != (
            game_id,
            home,
            away,
            first["season"],
        ):
            raise ValueError(f"{context}: inconsistent game metadata.")
        if event["event_sequence"] in sequences:
            raise ValueError(f"{context}: duplicate event sequence.")
        sequences.add(event["event_sequence"])
        possession, defense = event["possession_team_id"], event["defense_team_id"]
        if any(team is not None and team not in (home, away) for team in (possession, defense)):
            raise ValueError(f"{context}: participant does not belong to the game.")
        if possession is not None and possession == defense:
            raise ValueError(f"{context}: possession and defense teams must differ.")

    fingerprint_input = [
        [event["event_sequence"], event["source_record_hash"]] for event in ordered
    ]
    provenance = {
        "source_event_count": len(ordered),
        "source_max_observed_at": max(event["observed_at"] for event in ordered),
        "source_fingerprint": hashlib.sha256(
            json.dumps(fingerprint_input, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        ).hexdigest(),
    }
    eligible = [event for event in ordered if is_eligible_play(event)]
    rows = []
    for team, opponent, is_home in ((home, away, True), (away, home, False)):
        offense = calculate_metrics([e for e in eligible if e["possession_team_id"] == team])
        defense = calculate_metrics([e for e in eligible if e["defense_team_id"] == team])
        row = {
            "game_id": game_id,
            "team_id": team,
            "opponent_team_id": opponent,
            "is_home": is_home,
            "feature_version": TEAM_GAME_PBP_FEATURE_VERSION,
            **provenance,
        }
        for metric, (offense_column, defense_column) in METRIC_COLUMNS.items():
            row[offense_column] = offense[metric]
            row[defense_column] = defense[metric]
        rows.append(row)
    return rows
