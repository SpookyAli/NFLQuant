"""Deterministic rolling form from caller-selected, timestamped player-game versions."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any

from nfl_quant.features.player_game_usage.calculator import calculate_player_game_usage
from nfl_quant.features.player_game_usage.definitions import IDENTITY_FIELDS
from nfl_quant.features.player_pregame_rolling.definitions import (
    AVERAGE_METRICS,
    CONTEXT_FIELDS,
    HISTORY_FIELDS,
    PLAYER_PREGAME_ROLLING_VERSION,
    RATIO_METRICS,
    SEASON_PHASES,
    SOURCE_FEATURE_VERSION,
    WINDOW_SIZES,
)
from nfl_quant.ingestion.nflverse.player_stats_contract import integer


def _rows(values, label):
    if isinstance(values, (str, bytes, Mapping)) or not isinstance(values, Iterable):
        raise ValueError(f"{label} must be an iterable of mappings")
    rows = list(values)
    if any(not isinstance(row, Mapping) for row in rows):
        raise ValueError(f"Each {label} row must be a mapping")
    return rows


def _required(row, fields):
    missing = set(fields) - row.keys()
    if missing:
        raise ValueError(f"Missing required fields: {sorted(missing)}")


def _utc(value, field):
    try:
        if not isinstance(value, datetime) or value.utcoffset() is None:
            raise ValueError
        return value.astimezone(UTC)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be a timezone-aware datetime representable in UTC") from exc


def _period(row):
    season = integer(row["season"], "season", 1920, 32767)
    phase = row["season_phase"]
    if not isinstance(phase, str) or phase not in SEASON_PHASES:
        raise ValueError(f"season_phase must be one of {SEASON_PHASES}")
    return dict(season=season, season_phase=phase)


def _history_index(rows):
    # PA-01 owns the seven-stat domain, canonical grain and per-game arithmetic.
    usage = calculate_player_game_usage(rows)
    metadata = {}
    for row in rows:
        _required(row, HISTORY_FIELDS)
        period = _period(row)
        clocks = {
            name: _utc(row[name], name) for name in ("kickoff_at", "completed_at", "available_at")
        }
        if not clocks["kickoff_at"] < clocks["completed_at"] <= clocks["available_at"]:
            raise ValueError("History requires kickoff_at < completed_at <= available_at")
        metadata[row["game_id"], row["player_id"]] = {**period, **clocks}
    index = defaultdict(list)
    for row in usage:
        value = {**row, **metadata[row["game_id"], row["player_id"]]}
        index[value["player_id"], value["season"]].append(value)
    for history in index.values():
        history.sort(key=lambda row: (row["kickoff_at"], row["game_id"]))
    return index


def _contexts(rows):
    output, seen = [], set()
    for row in rows:
        _required(row, CONTEXT_FIELDS)
        values = {name: integer(row[name], name, 1, 2**63 - 1) for name in IDENTITY_FIELDS}
        values.update(_period(row))
        kickoff = _utc(row["kickoff_at"], "kickoff_at")
        cutoff = _utc(row["information_cutoff_at"], "information_cutoff_at")
        if cutoff > kickoff:
            raise ValueError("information_cutoff_at must be <= target kickoff_at")
        identity = (values["game_id"], values["player_id"], cutoff)
        if identity in seen:
            raise ValueError(f"Duplicate prediction-context identity: {identity}")
        seen.add(identity)
        output.append({**values, "target_kickoff_at": kickoff, "information_cutoff_at": cutoff})
    return sorted(
        output,
        key=lambda row: (
            row["target_kickoff_at"],
            row["game_id"],
            row["player_id"],
            row["information_cutoff_at"],
        ),
    )


def _aggregate(rows):
    totals = {name: sum(row[name] for row in rows) for name in AVERAGE_METRICS}
    averages = {
        f"avg_{name}": total / len(rows) if rows else None for name, total in totals.items()
    }
    ratios = {
        name: totals[numerator] / totals[denominator] if totals[denominator] else None
        for name, (numerator, denominator) in RATIO_METRICS.items()
    }
    return {**averages, **ratios}


def calculate_player_pregame_rolling(
    history: Iterable[Mapping[str, Any]], contexts: Iterable[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Return fresh rows at (game_id, player_id, information_cutoff_at) grain.

    All inputs are validated, including ineligible history. The caller selects one
    coherent statistic version per player-game and supplies its true availability.
    Team changes retain history. Equal-cutoff completion/availability is excluded.
    """
    index = _history_index(_rows(history, "history"))
    targets = _contexts(_rows(contexts, "contexts"))
    output = []
    for target in targets:
        cutoff = target["information_cutoff_at"]
        eligible = [
            row
            for row in index.get((target["player_id"], target["season"]), ())
            if (
                row["season_phase"] == target["season_phase"] == "regular"
                and row["game_id"] != target["game_id"]
                and row["kickoff_at"] < target["target_kickoff_at"]
                and row["completed_at"] < cutoff
                and row["available_at"] < cutoff
            )
        ]
        result = {
            **target,
            "feature_version": PLAYER_PREGAME_ROLLING_VERSION,
            "source_feature_version": SOURCE_FEATURE_VERSION,
        }
        for window, size in WINDOW_SIZES.items():
            selected = eligible if size is None else eligible[-size:]
            result[f"{window}_games"] = len(selected)
            result.update(
                {f"{window}_{name}": value for name, value in _aggregate(selected).items()}
            )
        output.append(result)
    return output
