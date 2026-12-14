"""Descriptive variability, not calibrated predictive distributions or probabilities."""

from collections.abc import Iterable, Mapping
from math import sqrt
from statistics import mean, median, pvariance
from typing import Any

from nfl_quant.features.player_pregame_rolling import selection
from nfl_quant.features.player_pregame_rolling.definitions import (
    AVERAGE_METRICS,
    SOURCE_FEATURE_VERSION,
)
from nfl_quant.features.player_production_consistency.definitions import (
    CONSISTENCY_METRICS,
    PLAYER_PRODUCTION_CONSISTENCY_VERSION,
)


def _quantile(ordered, p):
    position = (len(ordered) - 1) * p
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _describe(values):
    if not values:
        return dict.fromkeys(CONSISTENCY_METRICS)
    ordered = sorted(values)
    center = median(ordered)
    average = mean(values)
    variance = pvariance(values)
    stddev = sqrt(variance)
    q1 = _quantile(ordered, 0.25)
    q3 = _quantile(ordered, 0.75)
    return dict(
        median=center,
        min=ordered[0],
        max=ordered[-1],
        variance=variance,
        stddev=stddev,
        q1=q1,
        q3=q3,
        iqr=q3 - q1,
        mad=median(abs(value - center) for value in values),
        zero_rate=values.count(0) / len(values),
        cv=stddev / average if ordered[0] >= 0 and average > 0 else None,
    )


def calculate_player_production_consistency(
    history: Iterable[Mapping[str, Any]], contexts: Iterable[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Return fresh 375-field rows at PA-02's player-game/cutoff grain.

    Shared selection owns validation and eligibility. Observed zeroes count;
    absent games are never filled. Truthful version availability is caller-owned.
    """
    output = []
    for target, windows in selection.select_player_pregame_windows(history, contexts):
        result = {
            **target,
            "feature_version": PLAYER_PRODUCTION_CONSISTENCY_VERSION,
            "source_feature_version": SOURCE_FEATURE_VERSION,
        }
        for window, selected in windows.items():
            result[f"{window}_games"] = len(selected)
            summaries = {
                statistic: _describe([row[statistic] for row in selected])
                for statistic in AVERAGE_METRICS
            }
            result.update(
                {
                    f"{window}_{metric}_{statistic}": summaries[statistic][metric]
                    for metric in CONSISTENCY_METRICS
                    for statistic in AVERAGE_METRICS
                }
            )
        output.append(result)
    return output
