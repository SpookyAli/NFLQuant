"""Deterministic rolling form from caller-selected, timestamped player-game versions."""

from collections.abc import Iterable, Mapping
from typing import Any

from nfl_quant.features.player_pregame_rolling import selection
from nfl_quant.features.player_pregame_rolling.definitions import (
    AVERAGE_METRICS,
    PLAYER_PREGAME_ROLLING_VERSION,
    RATIO_METRICS,
    SOURCE_FEATURE_VERSION,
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
    output = []
    for target, windows in selection.select_player_pregame_windows(history, contexts):
        result = {
            **target,
            "feature_version": PLAYER_PREGAME_ROLLING_VERSION,
            "source_feature_version": SOURCE_FEATURE_VERSION,
        }
        for window, selected in windows.items():
            result[f"{window}_games"] = len(selected)
            result.update(
                {f"{window}_{name}": value for name, value in _aggregate(selected).items()}
            )
        output.append(result)
    return output
