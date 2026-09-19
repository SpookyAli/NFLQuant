"""Fold isolation, fixed pipeline, comparator leakage, and pooled metric arithmetic."""

import numpy as np
import pytest
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.spread_home_margin import evaluation
from nfl_quant.models.spread_home_margin.model import build_pipeline


def test_pipeline_contract_and_signed_predictions():
    pipeline = build_pipeline()
    imputer, scaler, ridge = (pipeline.named_steps[name] for name in ("imputer", "scaler", "ridge"))
    assert isinstance(imputer, SimpleImputer)
    assert (imputer.strategy, imputer.add_indicator, imputer.keep_empty_features) == (
        "median",
        True,
        True,
    )
    assert isinstance(scaler, StandardScaler)
    assert isinstance(ridge, Ridge) and ridge.alpha == 10.0
    x = np.zeros((20, 120))
    x[:, 2] = np.arange(20)
    x[:, 3] = np.nan
    y = np.arange(20) - 9.5
    predicted = pipeline.fit(x, y).predict(x)
    assert predicted.shape == (20,)
    assert predicted[0] < 0 < predicted[-1]
    assert np.all(np.isfinite(predicted))
    assert pipeline.named_steps["imputer"].transform(x).shape[1] == 121


def test_expanding_contract():
    folds = evaluation.expanding_season_folds([2020, 2018, 2019, 2018])
    assert folds == (((2018,), 2019), ((2018, 2019), 2020))
    assert len(evaluation.expanding_season_folds(range(2018, 2026))) == 7
    for seasons in ([], [2018], [2018, 2018]):
        with pytest.raises(ValueError, match="At least two"):
            evaluation.expanding_season_folds(seasons)


def test_fold_only_preprocessing_and_benchmark(monkeypatch, spread_row_factory):
    column = MODEL_FEATURE_COLUMNS[2]
    rows = [
        spread_row_factory(1, 2018, target_home_margin=-2),
        spread_row_factory(2, 2018, target_home_margin=6),
        spread_row_factory(3, 2019, target_home_margin=1000),
    ]
    rows[0][column], rows[1][column], rows[2][column] = 2.0, None, 10000.0
    pipelines = []

    def fresh():
        pipeline = build_pipeline()
        pipelines.append(pipeline)
        return pipeline

    monkeypatch.setattr(evaluation, "build_pipeline", fresh)
    result = evaluation.evaluate_walk_forward(rows, [2018, 2019])
    assert pipelines[0].named_steps["imputer"].statistics_[2] == 2.0
    assert pipelines[0].named_steps["scaler"].mean_[2] == 2.0
    assert result.folds[0]["benchmark_prediction"] == 2.0
    rows[-1]["target_home_margin"] = -1000
    changed = evaluation.evaluate_walk_forward(rows, [2018, 2019])
    assert changed.folds[0]["benchmark_prediction"] == 2.0
    assert (
        changed.predictions[0]["predicted_home_margin"]
        == result.predictions[0]["predicted_home_margin"]
    )
    assert pipelines[0] is not pipelines[1]


def test_deterministic_oof_membership(spread_rows):
    first = evaluation.evaluate_walk_forward(list(reversed(spread_rows)), [2020, 2018, 2019])
    second = evaluation.evaluate_walk_forward(spread_rows, [2018, 2019, 2020])
    assert first == second
    assert len(first.predictions) == 6
    assert {row["season"] for row in first.predictions} == {2019, 2020}
    assert [row["game_id"] for row in first.predictions] == [4, 5, 6, 7, 8, 9]
    assert [fold["n_train"] for fold in first.folds] == [3, 6]
    assert [fold["n_test"] for fold in first.folds] == [3, 3]


def test_metrics_and_pooled_oof():
    metrics = evaluation.regression_metrics([1, 4], [3, 3])
    assert metrics["mae"] == 1.5
    assert metrics["rmse"] == pytest.approx(np.sqrt(2.5))
    assert metrics["mean_error"] == 0.5
    assert metrics["mean_actual_margin"] == 2.5
    assert metrics["mean_predicted_margin"] == 3.0
    predictions = [
        {
            "actual_home_margin": 0,
            "predicted_home_margin": value,
            "benchmark_predicted_home_margin": 1,
        }
        for value in (10, 0, 0, 0)
    ]
    aggregate = evaluation.aggregate_predictions(predictions)
    assert aggregate["games"] == 4
    assert aggregate["mae"] == 2.5  # Not (10 + 0) / 2 for folds sized 1 and 3.
    assert aggregate["rmse"] == 5.0
    assert aggregate["benchmark_mae"] == 1.0
    assert aggregate["benchmark_mean_error"] == 1.0


def test_empty_season_and_overlapping_dates_rejected(spread_rows):
    with pytest.raises(ValueError, match="No labeled.*2021"):
        evaluation.evaluate_walk_forward(spread_rows, [2018, 2021])
    spread_rows[0]["kickoff_at"] = spread_rows[-1]["kickoff_at"]
    with pytest.raises(ValueError, match="overlap"):
        evaluation.evaluate_walk_forward(spread_rows, [2018, 2019, 2020])


@pytest.mark.parametrize("actual, predicted", [([], []), ([1], [1, 2]), ([1], [float("inf")])])
def test_bad_metric_inputs(actual, predicted):
    with pytest.raises(ValueError):
        evaluation.regression_metrics(actual, predicted)
