"""Paired folds match V1 exactly and preserve train-only statistics."""

import numpy as np
import pytest

from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.spread_home_margin import evaluation as v1_evaluation
from nfl_quant.models.spread_home_margin.model import build_pipeline as build_v1_pipeline
from nfl_quant.models.spread_home_margin_nonlinear import evaluation
from nfl_quant.models.spread_home_margin_nonlinear.model import build_pipeline


def test_v1_reference_and_fold_membership_are_identical(nonlinear_rows):
    reference = v1_evaluation.evaluate_walk_forward(nonlinear_rows, [2018, 2019, 2020])
    result = evaluation.evaluate_walk_forward(list(reversed(nonlinear_rows)), [2020, 2018, 2019])
    assert result == evaluation.evaluate_walk_forward(nonlinear_rows, [2018, 2019, 2020])
    assert [(f["training_seasons"], f["test_season"]) for f in result.folds] == [
        (f["training_seasons"], f["test_season"]) for f in reference.folds
    ]
    for row, original in zip(result.predictions, reference.predictions, strict=True):
        assert row["game_id"] == original["game_id"]
        assert row["predicted_home_margin_v1"] == original["predicted_home_margin"]
        assert row["benchmark_predicted_home_margin"] == original["benchmark_predicted_home_margin"]
    assert evaluation.expanding_season_folds(range(2018, 2026))[-1] == (
        tuple(range(2018, 2025)),
        2025,
    )


def test_training_only_preprocessing_and_labels(monkeypatch, nonlinear_rows):
    rows = nonlinear_rows[:6]
    column = MODEL_FEATURE_COLUMNS[12]
    for row, value in zip(rows, [2, None, 4, 1000, 2000, 3000], strict=True):
        row[column] = value
    pipelines = {"v1": [], "hgb": []}

    def fresh(version):
        pipeline = build_pipeline() if version == "hgb" else build_v1_pipeline()
        pipelines[version].append(pipeline)
        return pipeline

    monkeypatch.setattr(evaluation, "build_pipeline", lambda: fresh("hgb"))
    monkeypatch.setattr(evaluation, "build_v1_pipeline", lambda: fresh("v1"))
    first = evaluation.evaluate_walk_forward(rows, [2018, 2019])
    for version in ("v1", "hgb"):
        assert pipelines[version][0].named_steps["imputer"].statistics_[12] == 3
        assert pipelines[version][0].named_steps["scaler"].mean_[12] == 3
    for row in rows[3:]:
        row["target_home_margin"] += 1000
    second = evaluation.evaluate_walk_forward(rows, [2018, 2019])
    for before, after in zip(first.predictions, second.predictions, strict=True):
        for field in (
            "predicted_home_margin_v1",
            "predicted_home_margin_hgb",
            "benchmark_predicted_home_margin",
        ):
            assert before[field] == after[field]
    assert first.folds[0]["benchmark_prediction"] == np.mean(
        [row["target_home_margin"] for row in rows[:3]]
    )
    assert len({id(p) for values in pipelines.values() for p in values}) == 4
    for row in rows[3:]:
        row[column] = -1000000
    evaluation.evaluate_walk_forward(rows, [2018, 2019])
    for version in ("v1", "hgb"):
        np.testing.assert_array_equal(
            pipelines[version][0]["imputer"].statistics_,
            pipelines[version][-1]["imputer"].statistics_,
        )
        np.testing.assert_array_equal(
            pipelines[version][0]["scaler"].mean_, pipelines[version][-1]["scaler"].mean_
        )


def test_comparison_arithmetic_and_pooled_metrics():
    summary = evaluation.comparison_metrics([0, 0], [1, -1], [3, -3], [2, 2])
    assert summary["mae"] == summary["rmse"] == 1
    assert summary["mean_error"] == 0
    assert summary["v1_mae"] == summary["v1_rmse"] == 3
    assert summary["benchmark_mean_error"] == 2
    assert summary["mae_improvement_vs_v1"] == summary["rmse_improvement_vs_v1"] == 2
    worse = evaluation.comparison_metrics([0], [4], [1], [0])
    assert worse["mae_improvement_vs_v1"] == -3
    rows = [
        {
            "actual_home_margin": 0,
            "predicted_home_margin_hgb": value,
            "predicted_home_margin_v1": 1,
            "benchmark_predicted_home_margin": 2,
        }
        for value in (10, 0, 0, 0)
    ]
    pooled = evaluation.aggregate_predictions(rows)
    assert pooled["games"] == 4
    assert pooled["mae"] == 2.5
    assert pooled["rmse"] == 5
    assert pooled["mae_improvement_vs_v1"] == -1.5


def test_missing_seasons_and_overlapping_kickoffs(nonlinear_rows):
    with pytest.raises(ValueError, match="At least two"):
        evaluation.evaluate_walk_forward(nonlinear_rows, [2018])
    with pytest.raises(ValueError, match="No labeled"):
        evaluation.evaluate_walk_forward(nonlinear_rows, [2018, 2021])
    nonlinear_rows[0]["kickoff_at"] = nonlinear_rows[-1]["kickoff_at"]
    with pytest.raises(ValueError, match="overlap"):
        evaluation.evaluate_walk_forward(nonlinear_rows, [2018, 2019, 2020])
