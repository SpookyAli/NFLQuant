"""Fold-local preprocessing, identical models and exact paired statistics."""

from copy import deepcopy

import numpy as np
import pytest

from nfl_quant.models.spread_home_margin import evaluation as baseline
from nfl_quant.models.spread_home_margin.model import build_pipeline
from nfl_quant.models.spread_home_margin_availability_ablation import evaluation as e
from nfl_quant.models.spread_home_margin_availability_ablation.dataset import prepare_cohort
from nfl_quant.models.spread_home_margin_availability_ablation.definitions import COHORTS


def test_frozen_fresh_models_and_baseline_control(monkeypatch, source_rows):
    rows, _, _ = prepare_cohort(*source_rows, COHORTS["primary"])
    pipelines = []

    def factory():
        pipeline = build_pipeline()
        pipelines.append(pipeline)
        return pipeline

    monkeypatch.setattr(e, "build_pipeline", factory)
    metrics, predictions = e.evaluate_walk_forward(rows, COHORTS["primary"].seasons)
    reference = baseline.evaluate_walk_forward(rows, COHORTS["primary"].seasons)
    assert len(pipelines) == len({id(p) for p in pipelines}) == 12
    assert len(predictions) == len({r["game_id"] for r in predictions}) == 18
    for p in pipelines:
        assert p["ridge"].alpha == 10 and p["ridge"].solver == "svd"
        assert p["imputer"].strategy == "median"
        assert p["imputer"].add_indicator and p["imputer"].keep_empty_features
        assert p["scaler"].__class__.__name__ == "StandardScaler"
    for got, expected in zip(predictions, reference.predictions, strict=True):
        assert got["game_id"] == expected["game_id"]
        assert got["control_predicted_home_margin"] == expected["predicted_home_margin"]
    for index, fold in enumerate(metrics["folds"]):
        assert fold["training_seasons"] == list(range(2018, 2019 + index))
        assert fold["test_season"] == 2019 + index
        assert fold["control_raw_feature_count"] == 120
        assert fold["treatment_raw_feature_count"] == 138


def test_train_only_preprocessing_and_labels(monkeypatch, source_rows):
    rows, _, _ = prepare_cohort(*source_rows, COHORTS["primary"])
    rows = deepcopy(rows[:6])
    from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS

    field = MODEL_FEATURE_COLUMNS[12]
    for row, value in zip(rows, [2, None, 4, 1000, 2000, 3000], strict=True):
        row[field] = value
    pipelines = []

    def factory():
        p = build_pipeline()
        pipelines.append(p)
        return p

    monkeypatch.setattr(e, "build_pipeline", factory)
    _, first = e.evaluate_walk_forward(rows, [2018, 2019])
    assert len(pipelines) == 2  # no final refit
    for p in pipelines:
        assert p["imputer"].statistics_[12] == 3
        assert p["scaler"].mean_[12] == 3
    assert pipelines[1]["scaler"].mean_[120] == 1
    assert all(i < 120 for i in pipelines[1]["imputer"].indicator_.features_)
    for r in rows[3:]:
        r["target_home_margin"] += 100
    _, second = e.evaluate_walk_forward(rows, [2018, 2019])
    for a, b in zip(first, second, strict=True):
        assert a["control_predicted_home_margin"] == b["control_predicted_home_margin"]
        assert a["availability_predicted_home_margin"] == b["availability_predicted_home_margin"]


def test_overlap_duplicates_and_absent_season_fail(source_rows):
    rows, _, _ = prepare_cohort(*source_rows, COHORTS["primary"])
    rows = deepcopy(rows[:6])
    with pytest.raises(ValueError, match="Duplicate"):
        e.evaluate_walk_forward(rows + [rows[0]], [2018, 2019])
    with pytest.raises(ValueError, match="No eligible"):
        e.evaluate_walk_forward(rows[:3], [2018, 2019])
    rows[0]["kickoff_at"] = rows[-1]["kickoff_at"]
    with pytest.raises(ValueError, match="overlap"):
        e.evaluate_walk_forward(rows, [2018, 2019])


def test_prediction_population_mismatch(monkeypatch, source_rows):
    rows, _, _ = prepare_cohort(*source_rows, COHORTS["primary"])

    def factory():
        p = build_pipeline()
        p.predict = lambda x: np.zeros(len(x) - 1)
        return p

    monkeypatch.setattr(e, "build_pipeline", factory)
    with pytest.raises(ValueError, match="prediction population"):
        e.evaluate_walk_forward(rows, COHORTS["primary"].seasons)


def test_bootstrap_exact_common_indices_and_sign():
    rows = [
        {"game_id": i, "control_error": c, "availability_error": a}
        for i, (c, a) in enumerate(((3, 1), (-2, -4), (8, 2)))
    ]
    result = e.paired_bootstrap(rows)
    assert result == e.paired_bootstrap(rows)
    assert result["resamples"] == 20_000 and result["seed"] == 42
    indices = np.random.default_rng(42).integers(0, 3, size=(20_000, 3))
    for field, diff in (
        ("mae", np.array([2, -2, 6])),
        ("mean_squared_error", np.array([8, -12, 60])),
    ):
        assert result[field]["mean_improvement"] == pytest.approx(diff.mean())
        assert (
            result[field]["ci_95"]
            == np.percentile(diff[indices].mean(axis=1), [2.5, 97.5]).tolist()
        )
    reversed_rows = [
        {**r, "control_error": r["availability_error"], "availability_error": r["control_error"]}
        for r in rows
    ]
    assert e.paired_bootstrap(reversed_rows)["mae"]["mean_improvement"] < 0


@pytest.mark.parametrize("value", [None, "bad", True, float("inf"), float("nan"), 1e308])
def test_invalid_bootstrap_errors_fail(value):
    with pytest.raises(ValueError):
        e.paired_bootstrap([{"game_id": 1, "control_error": value, "availability_error": 0}])


def test_empty_duplicate_bootstrap_and_duplicate_oof_fail():
    rows = [{"game_id": 1, "control_error": 2, "availability_error": 1}] * 2
    for bad in ([], rows):
        with pytest.raises(ValueError):
            e.paired_bootstrap(bad)
        with pytest.raises(ValueError):
            e.aggregate_predictions(bad)


def test_pooled_metrics_sign():
    rows = [
        {
            "game_id": i,
            "actual_home_margin": 0,
            "control_predicted_home_margin": 1,
            "availability_predicted_home_margin": value,
        }
        for i, value in enumerate((10, 0, 0, 0))
    ]
    metrics = e.aggregate_predictions(rows)
    assert metrics["treatment"]["mae"] == 2.5 and metrics["treatment"]["rmse"] == 5
    assert metrics["mae_improvement"] == -1.5 and metrics["rmse_improvement"] == -4
