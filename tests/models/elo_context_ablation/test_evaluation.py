"""Synthetic evaluation and independent statistical oracles."""

from copy import deepcopy
from datetime import UTC, datetime

import numpy as np
import pytest

from nfl_quant.models.spread_home_margin.model import build_pipeline
from nfl_quant.models.spread_home_margin_elo_context_ablation import evaluation as e
from nfl_quant.models.spread_home_margin_elo_context_ablation.definitions import PREDICTION_COLUMNS


def joined_rows(population):
    matrix, elo = population
    rows = []
    for season in range(2018, 2026):
        for i in range(2):
            row = deepcopy(matrix[0])
            row.update(
                game_id=season * 10 + i,
                season=season,
                kickoff_at=datetime(season, 9, 10 + i, tzinfo=UTC),
                target_home_margin=float(i + season - 2018),
                home_pregame_elo_rating=1500.0 + i,
                away_pregame_elo_rating=1490.0 - i,
            )
            rows.append(row)
    return rows


@pytest.mark.parametrize(
    "control,treatment,sign", [([2, 4], [1, 2], 1), ([1, 2], [2, 4], -1), ([2, 4], [2, 4], 0)]
)
def test_hand_metrics(control, treatment, sign):
    result = e.paired_metrics([0, 0], control, treatment)
    assert result["control"]["mae"] == np.mean(control)
    assert result["control"]["rmse"] == np.sqrt(np.mean(np.square(control)))
    assert np.sign(result["mae_improvement"]) == sign
    assert np.sign(result["rmse_improvement"]) == sign


@pytest.mark.parametrize(
    "bad",
    [None, 1, [], [True], [np.bool_(False)], ["1"], [[1]], [np.nan], [np.inf], [1, 2], [10**400]],
)
@pytest.mark.parametrize("position", [0, 1, 2])
def test_bad_vectors(bad, position):
    args = [[0], [1], [2]]
    args[position] = bad
    with pytest.raises(ValueError):
        e.paired_metrics(*args)


def test_metric_overflow():
    with pytest.raises(ValueError):
        e.paired_metrics([0], [1e200], [0])


def test_folds_pairing_and_training_only(population, monkeypatch):
    rows = joined_rows(population)
    instances = []

    class Spy:
        def __init__(self):
            self.pipeline = build_pipeline()
            instances.append(self)

        def fit(self, x, y):
            self.x, self.y = x.copy(), y.copy()
            self.pipeline.fit(x, y)
            return self

        def predict(self, x):
            self.test = x.copy()
            return self.pipeline.predict(x)

        def __getitem__(self, key):
            return self.pipeline[key]

    monkeypatch.setattr(e, "build_pipeline", Spy)
    metrics, predictions = e.evaluate_walk_forward(rows[::-1], range(2018, 2026))
    assert len(instances) == 14
    for index, fold in enumerate(metrics["folds"]):
        c, t = instances[2 * index : 2 * index + 2]
        assert fold["training_seasons"] == list(range(2018, 2019 + index))
        assert fold["test_season"] == 2019 + index
        assert fold["n_train"] == 2 * (index + 1)
        assert fold["n_test"] == 2
        assert c.x.shape == (fold["n_train"], 120)
        assert t.x.shape == (fold["n_train"], 122)
        np.testing.assert_array_equal(c.x, t.x[:, :120])
        np.testing.assert_array_equal(c.test, t.test[:, :120])
        np.testing.assert_array_equal(c.y, t.y)
        expected = [r for r in rows if r["season"] <= 2018 + index]
        np.testing.assert_array_equal(c.y, [r["target_home_margin"] for r in expected])
        assert c["scaler"].n_samples_seen_ == len(expected)
        assert t["scaler"].n_samples_seen_ == len(expected)
        assert fold["control_transformed_feature_count"] == 120
        assert fold["treatment_transformed_feature_count"] == 122
    assert [p["game_id"] for p in predictions] == [r["game_id"] for r in rows[2:]]
    for p, source in zip(predictions, rows[2:], strict=True):
        assert tuple(p) == PREDICTION_COLUMNS
        assert p["season"] == source["season"]
        for arm in ("control", "treatment"):
            error = p[f"{arm}_predicted_home_margin"] - p["actual_home_margin"]
            assert p[f"{arm}_error"] == error
            assert p[f"{arm}_absolute_error"] == abs(error)
            assert p[f"{arm}_squared_error"] == error**2
    assert metrics["aggregate_oof"]["games"] == 14
    assert metrics["season_direction"]["mae_treatment_better"] == sum(
        f["mae_improvement"] > 0 for f in metrics["folds"]
    )


@pytest.mark.parametrize("kind", ["overlap", "missing", "duplicate", "ineligible"])
def test_invalid_fold_population(population, kind):
    rows = joined_rows(population)
    if kind == "overlap":
        rows[0]["kickoff_at"] = rows[2]["kickoff_at"]
    elif kind == "missing":
        rows = rows[2:]
    elif kind == "duplicate":
        rows.append(dict(rows[0]))
    else:
        rows[0]["game_status"] = "scheduled"
    with pytest.raises(ValueError):
        e.evaluate_walk_forward(rows, range(2018, 2026))


def test_aggregate_pooled():
    rows = [
        dict(
            game_id=i,
            actual_home_margin=0,
            control_predicted_home_margin=v,
            treatment_predicted_home_margin=0,
        )
        for i, v in enumerate([9, 0, 0, 0])
    ]
    result = e.aggregate_predictions(rows)
    assert result["control"]["mae"] == 2.25
    assert result["control"]["rmse"] == 4.5
    for bad in ([], rows + [rows[0]]):
        with pytest.raises(ValueError):
            e.aggregate_predictions(bad)


def error_rows():
    return [
        dict(game_id=i, control_error=c, treatment_error=t)
        for i, (c, t) in enumerate([(1.0, 2.0), (4.0, -1.0), (-2.0, 0.0)])
    ]


def test_bootstrap_independent_oracle():
    rows = error_rows()
    actual = e.paired_bootstrap(rows)
    errors = np.array([[1.0, 2.0], [4.0, -1.0], [-2.0, 0.0]])
    differences = np.column_stack(
        (np.abs(errors[:, 0]) - np.abs(errors[:, 1]), errors[:, 0] ** 2 - errors[:, 1] ** 2)
    )
    indices = np.random.default_rng(42).integers(0, 3, size=(20_000, 3))
    replicates = differences[indices].mean(axis=1)
    assert actual == e.paired_bootstrap(rows)
    assert actual["resamples"] == 20_000
    assert actual["seed"] == 42
    assert actual["confidence_level"] == 0.95
    for i, name in enumerate(("mae", "mean_squared_error")):
        assert actual[name]["observed_mean_improvement"] == differences[:, i].mean()
        assert actual[name]["bootstrap_mean_improvement"] == replicates[:, i].mean()
        np.testing.assert_array_equal(
            actual[name]["ci_95"], np.percentile(replicates[:, i], [2.5, 97.5])
        )
    assert actual["mae"]["observed_mean_improvement"] != actual["mae"]["bootstrap_mean_improvement"]


@pytest.mark.parametrize("value", [True, np.bool_(False), "2", None, np.nan, np.inf, 1e200])
def test_bootstrap_bad_errors(value):
    rows = error_rows()
    rows[0]["control_error"] = value
    with pytest.raises(ValueError):
        e.paired_bootstrap(rows)


def test_bootstrap_bad_population():
    for rows in ([], error_rows() + [error_rows()[0]]):
        with pytest.raises(ValueError):
            e.paired_bootstrap(rows)


def gate_metrics(values):
    return {
        "aggregate_oof": dict(mae_improvement=values[0], rmse_improvement=values[1]),
        "bootstrap": {
            "mae": {"ci_95": [values[2], 5]},
            "mean_squared_error": {"ci_95": [values[3], 5]},
        },
        "season_direction": {"mae_treatment_better": 0, "rmse_treatment_better": 0},
    }


@pytest.mark.parametrize("index", range(4))
@pytest.mark.parametrize("value", [0, -1, np.nan, np.inf, -np.inf, True])
def test_gate_failures(index, value):
    values = [1.0] * 4
    values[index] = value
    if not np.isfinite(value) or isinstance(value, bool):
        with pytest.raises(ValueError):
            e.promotion_assessment(gate_metrics(values))
    else:
        result = e.promotion_assessment(gate_metrics(values))
        assert not result["eligible"]
        assert not result["conditions"][index]["passed"]
        assert not result["automatic_promotion"]


def test_all_gate_conditions_required_and_direction_irrelevant():
    metrics = gate_metrics([1.0] * 4)
    result = e.promotion_assessment(metrics)
    assert result["eligible"]
    assert not result["automatic_promotion"]
    metrics["season_direction"] = {"mae_treatment_better": 7, "rmse_treatment_better": 7}
    assert e.promotion_assessment(metrics) == result


def test_zero_season_direction_is_not_improvement(population, monkeypatch):
    from types import SimpleNamespace

    class ZeroPipeline:
        def fit(self, x, y):
            self.ridge = SimpleNamespace(n_features_in_=x.shape[1])
            return self

        def predict(self, x):
            return np.zeros(len(x))

        def __getitem__(self, key):
            assert key == "ridge"
            return self.ridge

    monkeypatch.setattr(e, "build_pipeline", ZeroPipeline)
    metrics, _ = e.evaluate_walk_forward(joined_rows(population), range(2018, 2026))
    assert metrics["season_direction"] == {
        "test_seasons": 7,
        "mae_treatment_better": 0,
        "rmse_treatment_better": 0,
    }


@pytest.mark.parametrize("kind", ["missing", "duplicate"])
def test_exact_oof_validation(population, monkeypatch, kind):
    folds = e.expanding_season_folds(range(2018, 2026))
    bad = folds[:-1] if kind == "missing" else (*folds, folds[-1])
    monkeypatch.setattr(e, "expanding_season_folds", lambda seasons: bad)
    with pytest.raises(ValueError, match="OOF population"):
        e.evaluate_walk_forward(joined_rows(population), range(2018, 2026))


def test_bootstrap_mean_overflow():
    rows = [dict(game_id=i, control_error=1e154, treatment_error=0.0) for i in range(3)]
    with pytest.raises(ValueError, match="overflowed"):
        e.paired_bootstrap(rows)
