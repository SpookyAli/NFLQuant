"""Controlled, paired expanding-season comparison of V2, frozen V1, and train mean."""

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
from nfl_quant.models.spread_home_margin.evaluation import (
    expanding_season_folds,
    regression_metrics,
)
from nfl_quant.models.spread_home_margin.model import build_pipeline as build_v1_pipeline
from nfl_quant.models.spread_home_margin_v2.model import build_pipeline


@dataclass(frozen=True, slots=True)
class MatchupEvaluationResult:
    """Paired OOF records, per-fold summaries, and pooled comparison metrics."""

    folds: tuple[dict[str, Any], ...]
    predictions: tuple[dict[str, Any], ...]
    aggregate_oof: dict[str, Any]


def comparison_metrics(actual, predicted_v2, predicted_v1, benchmark) -> dict[str, float]:
    """Positive MAE/RMSE differences mean V2 improved; no improvement is assumed."""

    v2 = regression_metrics(actual, predicted_v2)
    v1 = regression_metrics(actual, predicted_v1)
    constant = regression_metrics(actual, benchmark)
    return {
        **v2,
        **{f"v1_{key}": value for key, value in v1.items()},
        **{f"benchmark_{key}": value for key, value in constant.items()},
        "mae_improvement_vs_v1": v1["mae"] - v2["mae"],
        "rmse_improvement_vs_v1": v1["rmse"] - v2["rmse"],
    }


def aggregate_predictions(predictions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Pool individual test-game errors rather than average fold summaries."""

    return {
        "games": len(predictions),
        **comparison_metrics(
            [row["actual_home_margin"] for row in predictions],
            [row["predicted_home_margin_v2"] for row in predictions],
            [row["predicted_home_margin_v1"] for row in predictions],
            [row["benchmark_predicted_home_margin"] for row in predictions],
        ),
    }


def evaluate_walk_forward(
    rows: Sequence[Mapping[str, Any]], seasons: Sequence[int]
) -> MatchupEvaluationResult:
    """Fit two independent pipelines on identical train/test rows in every V1 fold."""

    seasons = normalize_training_seasons(seasons)
    rows = prepare_training_rows(rows, seasons)
    for season in seasons:
        if not any(row["season"] == season for row in rows):
            raise ValueError(f"No labeled final training rows for requested season {season}.")
    folds, predictions = [], []
    for training_seasons, test_season in expanding_season_folds(seasons):
        train = [row for row in rows if row["season"] in training_seasons]
        test = [row for row in rows if row["season"] == test_season]
        if max(row["kickoff_at"] for row in train) >= min(row["kickoff_at"] for row in test):
            raise ValueError(
                "Training/test season kickoff ranges overlap; chronological leakage risk."
            )
        x_train, y_train = feature_array(train), target_array(train)
        x_test, y_test = feature_array(test), target_array(test)
        v2, v1 = build_pipeline(), build_v1_pipeline()
        v2.fit(x_train, y_train)
        v1.fit(x_train, y_train)
        predicted_v2, predicted_v1 = v2.predict(x_test), v1.predict(x_test)
        benchmark_prediction = float(np.mean(y_train))
        benchmark = np.full(len(test), benchmark_prediction)
        folds.append(
            {
                "training_seasons": list(training_seasons),
                "test_season": test_season,
                "n_train": len(train),
                "n_test": len(test),
                "benchmark_prediction": benchmark_prediction,
                **comparison_metrics(y_test, predicted_v2, predicted_v1, benchmark),
            }
        )
        for row, actual, p2, p1 in zip(test, y_test, predicted_v2, predicted_v1, strict=True):
            record = {
                key: row[key]
                for key in ("game_id", "season", "kickoff_at", "home_team_id", "away_team_id")
            }
            record.update(
                actual_home_margin=float(actual),
                benchmark_predicted_home_margin=benchmark_prediction,
                benchmark_error=benchmark_prediction - float(actual),
            )
            for name, predicted in (("v2", p2), ("v1", p1)):
                error = float(predicted - actual)
                record.update(
                    {
                        f"predicted_home_margin_{name}": float(predicted),
                        f"error_{name}": error,
                        f"absolute_error_{name}": abs(error),
                        f"squared_error_{name}": error**2,
                    }
                )
            predictions.append(record)
    predictions.sort(key=lambda row: (row["kickoff_at"], row["game_id"]))
    return MatchupEvaluationResult(
        tuple(folds), tuple(predictions), aggregate_predictions(predictions)
    )
