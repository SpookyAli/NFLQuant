"""Expanding-season out-of-fold evaluation and training-mean comparator."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from nfl_quant.models.spread_home_margin.dataset import (
    feature_array,
    prepare_training_rows,
    target_array,
)
from nfl_quant.models.spread_home_margin.definitions import normalize_training_seasons
from nfl_quant.models.spread_home_margin.model import build_pipeline


@dataclass(frozen=True, slots=True)
class WalkForwardResult:
    """Per-fold summaries and individual chronologically ordered OOF predictions."""

    folds: tuple[dict[str, Any], ...]
    predictions: tuple[dict[str, Any], ...]
    aggregate_oof: dict[str, Any]


def expanding_season_folds(seasons: Sequence[int]) -> tuple[tuple[tuple[int, ...], int], ...]:
    """Train on each requested prefix and test only the next season."""

    seasons = normalize_training_seasons(seasons)
    return tuple((seasons[:index], seasons[index]) for index in range(1, len(seasons)))


def regression_metrics(actual, predicted) -> dict[str, float]:
    """Error is prediction minus actual; RMSE uses individual squared errors."""

    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    if actual.ndim != 1 or actual.shape != predicted.shape or actual.size == 0:
        raise ValueError("Metrics require equally sized, nonempty one-dimensional arrays.")
    if not np.all(np.isfinite(actual)) or not np.all(np.isfinite(predicted)):
        raise ValueError("Metrics require finite actuals and predictions.")
    error = predicted - actual
    return {
        "mae": float(np.mean(np.abs(error))),
        "rmse": float(np.sqrt(np.mean(error**2))),
        "mean_error": float(np.mean(error)),
        "mean_actual_margin": float(np.mean(actual)),
        "mean_predicted_margin": float(np.mean(predicted)),
    }


def aggregate_predictions(predictions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute pooled metrics from every OOF game, never by averaging fold metrics."""

    actual = [row["actual_home_margin"] for row in predictions]
    predicted = [row["predicted_home_margin"] for row in predictions]
    benchmark = [row["benchmark_predicted_home_margin"] for row in predictions]
    benchmark_metrics = regression_metrics(actual, benchmark)
    return {
        "games": len(predictions),
        **regression_metrics(actual, predicted),
        **{f"benchmark_{key}": value for key, value in benchmark_metrics.items()},
    }


def evaluate_walk_forward(
    rows: Sequence[Mapping[str, Any]], seasons: Sequence[int]
) -> WalkForwardResult:
    """Fit a new pipeline on training rows only for every deterministic outer fold."""

    seasons = normalize_training_seasons(seasons)
    rows = prepare_training_rows(rows, seasons)
    for season in seasons:
        if not any(row["season"] == season for row in rows):
            raise ValueError(f"No labeled final training rows for requested season {season}.")
    folds = []
    predictions = []
    for training_seasons, test_season in expanding_season_folds(seasons):
        train = [row for row in rows if row["season"] in training_seasons]
        test = [row for row in rows if row["season"] == test_season]
        if max(row["kickoff_at"] for row in train) >= min(row["kickoff_at"] for row in test):
            raise ValueError(
                "Training/test season kickoff ranges overlap; chronological leakage risk."
            )
        x_train, y_train = feature_array(train), target_array(train)
        x_test, y_test = feature_array(test), target_array(test)
        pipeline = build_pipeline()
        pipeline.fit(x_train, y_train)
        predicted = pipeline.predict(x_test)
        benchmark_prediction = float(np.mean(y_train))
        benchmark = np.full(len(test), benchmark_prediction)
        benchmark_metrics = regression_metrics(y_test, benchmark)
        folds.append(
            {
                "training_seasons": list(training_seasons),
                "test_season": test_season,
                "n_train": len(train),
                "n_test": len(test),
                **regression_metrics(y_test, predicted),
                "benchmark_prediction": benchmark_prediction,
                **{f"benchmark_{key}": value for key, value in benchmark_metrics.items()},
            }
        )
        for row, actual, prediction in zip(test, y_test, predicted, strict=True):
            error = float(prediction - actual)
            predictions.append(
                {
                    **{
                        key: row[key]
                        for key in (
                            "game_id",
                            "season",
                            "kickoff_at",
                            "home_team_id",
                            "away_team_id",
                        )
                    },
                    "actual_home_margin": float(actual),
                    "predicted_home_margin": float(prediction),
                    "error": error,
                    "absolute_error": abs(error),
                    "squared_error": error**2,
                    "benchmark_predicted_home_margin": benchmark_prediction,
                    "benchmark_error": benchmark_prediction - float(actual),
                }
            )
    predictions.sort(key=lambda row: (row["kickoff_at"], row["game_id"]))
    return WalkForwardResult(tuple(folds), tuple(predictions), aggregate_predictions(predictions))
