"""Controlled, paired expanding-season comparison of HGB, frozen V1, and train mean."""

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
from nfl_quant.models.spread_home_margin_nonlinear.model import build_pipeline


@dataclass(frozen=True, slots=True)
class NonlinearEvaluationResult:
    """Paired OOF records, per-fold summaries, and pooled comparison metrics."""

    folds: tuple[dict[str, Any], ...]
    predictions: tuple[dict[str, Any], ...]
    aggregate_oof: dict[str, Any]


def comparison_metrics(actual, predicted_hgb, predicted_v1, benchmark) -> dict[str, float]:
    """Positive MAE/RMSE differences mean HGB improved; no improvement is assumed."""

    hgb = regression_metrics(actual, predicted_hgb)
    v1 = regression_metrics(actual, predicted_v1)
    constant = regression_metrics(actual, benchmark)
    return {
        **hgb,
        **{f"v1_{key}": value for key, value in v1.items()},
        **{f"benchmark_{key}": value for key, value in constant.items()},
        "mae_improvement_vs_v1": v1["mae"] - hgb["mae"],
        "rmse_improvement_vs_v1": v1["rmse"] - hgb["rmse"],
    }


def aggregate_predictions(predictions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Pool individual test-game errors rather than average fold summaries."""

    return {
        "games": len(predictions),
        **comparison_metrics(
            [row["actual_home_margin"] for row in predictions],
            [row["predicted_home_margin_hgb"] for row in predictions],
            [row["predicted_home_margin_v1"] for row in predictions],
            [row["benchmark_predicted_home_margin"] for row in predictions],
        ),
    }


def evaluate_walk_forward(
    rows: Sequence[Mapping[str, Any]], seasons: Sequence[int]
) -> NonlinearEvaluationResult:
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
        hgb, v1 = build_pipeline(), build_v1_pipeline()
        hgb.fit(x_train, y_train)
        v1.fit(x_train, y_train)
        predicted_hgb, predicted_v1 = hgb.predict(x_test), v1.predict(x_test)
        benchmark_prediction = float(np.mean(y_train))
        benchmark = np.full(len(test), benchmark_prediction)
        folds.append(
            {
                "training_seasons": list(training_seasons),
                "test_season": test_season,
                "n_train": len(train),
                "n_test": len(test),
                "benchmark_prediction": benchmark_prediction,
                **comparison_metrics(y_test, predicted_hgb, predicted_v1, benchmark),
            }
        )
        for row, actual, p2, p1 in zip(test, y_test, predicted_hgb, predicted_v1, strict=True):
            record = {
                key: row[key]
                for key in ("game_id", "season", "kickoff_at", "home_team_id", "away_team_id")
            }
            record.update(
                actual_home_margin=float(actual),
                benchmark_predicted_home_margin=benchmark_prediction,
                benchmark_error=benchmark_prediction - float(actual),
            )
            for name, predicted in (("hgb", p2), ("v1", p1)):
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
    return NonlinearEvaluationResult(
        tuple(folds), tuple(predictions), aggregate_predictions(predictions)
    )
