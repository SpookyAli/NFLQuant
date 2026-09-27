"""Synthetic evaluation and independently computed statistical expectations."""

from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from nfl_quant.models.spread_home_margin.model import build_pipeline
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation import evaluation as e
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation.dataset import (
    paired_arrays,
    prepare_cohort,
)
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation.definitions import (
    COHORTS,
    PREDICTION_COLUMNS,
)


@pytest.fixture
def rows(inputs):
    result = []
    for season in range(2018, 2026):
        data = deepcopy(inputs)
        for group in data:
            for row in group:
                row["game_id"] = season
                row["season"] = season
                field = "kickoff_at" if "kickoff_at" in row else "target_kickoff_at"
                row[field] = row[field].replace(year=season)
        for row in data[1]:
            row["availability_source_time_basis"] = (
                "week_aligned_backfill" if season == 2025 else "source_modified"
            )
        data[0][0]["target_home_margin"] = season - 2020
        result.extend(prepare_cohort(*data, COHORTS["sensitivity"])[0])
    return result


@pytest.fixture(autouse=True)
def small_bootstrap(monkeypatch):
    monkeypatch.setattr(e, "BOOTSTRAP_RESAMPLES", 37)


def predictions():
    return [
        dict(
            game_id=i,
            actual_home_margin=0.0,
            control_predicted_home_margin=c,
            treatment_predicted_home_margin=t,
            control_error=c,
            treatment_error=t,
        )
        for i, (c, t) in enumerate(((3.0, 1.0), (-4.0, -2.0), (0.0, 2.0)))
    ]


def test_pipeline_contract():
    pipeline = build_pipeline()
    assert list(pipeline.named_steps) == ["imputer", "scaler", "ridge"]
    imputer, scaler, ridge = pipeline.steps[0][1], pipeline.steps[1][1], pipeline.steps[2][1]
    assert isinstance(imputer, SimpleImputer) and imputer.strategy == "median"
    assert imputer.add_indicator is True and imputer.keep_empty_features is True
    assert isinstance(scaler, StandardScaler)
    assert isinstance(ridge, Ridge) and ridge.alpha == 10.0 and ridge.solver == "svd"


@pytest.mark.parametrize("end,fold_count", [(2024, 6), (2025, 7)])
def test_folds_fresh_pipelines_and_paired_inputs(rows, monkeypatch, end, fold_count):
    selected = [r for r in rows if r["season"] <= end]
    created = []

    class Spy:
        def __init__(self):
            self.pipeline = build_pipeline()
            created.append(self)

        def fit(self, x, y):
            self.x, self.y = x.copy(), y.copy()
            self.pipeline.fit(x, y)
            return self

        def predict(self, x):
            self.test_x = x.copy()
            return self.pipeline.predict(x)

        def __getitem__(self, key):
            return self.pipeline[key]

    monkeypatch.setattr(e, "build_pipeline", Spy)
    metrics, output = e.evaluate_walk_forward(selected[::-1], list(range(end, 2017, -1)))
    assert len(metrics["folds"]) == fold_count
    assert (
        len(created) == fold_count * 2 and len({id(p.pipeline) for p in created}) == fold_count * 2
    )
    for index, fold in enumerate(metrics["folds"]):
        year = 2019 + index
        assert fold["training_seasons"] == list(range(2018, year))
        assert fold["test_season"] == year
        assert (fold["n_train"], fold["n_test"]) == (index + 1, 1)
        assert (fold["control_raw_feature_count"], fold["treatment_raw_feature_count"]) == (
            120,
            168,
        )
        train = [r for r in selected if r["season"] < year]
        test = [r for r in selected if r["season"] == year]
        for arm in range(2):
            spy = created[2 * index + arm]
            np.testing.assert_array_equal(spy.x, paired_arrays(train)[arm])
            np.testing.assert_array_equal(spy.test_x, paired_arrays(test)[arm])
            np.testing.assert_array_equal(spy.y, [r["target_home_margin"] for r in train])
            name = "control" if arm == 0 else "treatment"
            assert fold[f"{name}_transformed_feature_count"] == spy["ridge"].n_features_in_
    assert [r["game_id"] for r in output] == list(range(2019, end + 1))
    assert output == sorted(output, key=lambda r: (r["kickoff_at"], r["game_id"]))
    for row in output:
        assert tuple(row) == PREDICTION_COLUMNS
        assert row["season"] == row["game_id"]
        for arm in ("control", "treatment"):
            error = row[f"{arm}_predicted_home_margin"] - row["actual_home_margin"]
            assert row[f"{arm}_error"] == error
            assert row[f"{arm}_absolute_error"] == abs(error)
            assert row[f"{arm}_squared_error"] == error**2
        assert (
            row["absolute_error_improvement"]
            == row["control_absolute_error"] - row["treatment_absolute_error"]
        )
        assert (
            row["squared_error_improvement"]
            == row["control_squared_error"] - row["treatment_squared_error"]
        )
    assert metrics["aggregate_oof"] == e.aggregate_predictions(output)
    assert metrics["season_direction"] == dict(
        test_seasons=fold_count,
        mae_treatment_better=sum(f["mae_improvement"] > 0 for f in metrics["folds"]),
        rmse_treatment_better=sum(f["rmse_improvement"] > 0 for f in metrics["folds"]),
    )


@pytest.mark.parametrize("mode", ["missing_season", "ineligible", "duplicate", "overlap"])
def test_bad_input_population(rows, mode):
    if mode == "missing_season":
        rows.pop(2)
    elif mode == "ineligible":
        rows[0]["game_status"] = "scheduled"
    elif mode == "duplicate":
        rows.append(deepcopy(rows[1]))
    else:
        rows[0]["kickoff_at"] = rows[1]["kickoff_at"]
    with pytest.raises(ValueError):
        e.evaluate_walk_forward(rows, range(2018, 2026))


@pytest.mark.parametrize("value", [np.nan, np.inf, -np.inf, "bad", 1e308])
def test_bad_predictions(rows, monkeypatch, value):
    class BadPipeline:
        def fit(self, x, y):
            return self

        def predict(self, x):
            return np.full(len(x), value)

        def __getitem__(self, key):
            return SimpleNamespace(n_features_in_=120)

    monkeypatch.setattr(e, "build_pipeline", BadPipeline)
    with pytest.raises(ValueError):
        e.evaluate_walk_forward(rows[:2], [2018, 2019])


def test_arm_population_mismatch(rows, monkeypatch):
    pipeline = build_pipeline()
    monkeypatch.setattr(pipeline, "predict", lambda x: np.zeros(len(x) + 1))
    monkeypatch.setattr(e, "build_pipeline", lambda: pipeline)
    with pytest.raises(ValueError, match="population mismatch"):
        e.evaluate_walk_forward(rows[:2], [2018, 2019])


@pytest.mark.parametrize("mode", ["duplicate", "missing", "extra"])
def test_oof_population_guard(rows, monkeypatch, mode):
    folds = [((2018,), 2019)]
    if mode == "duplicate":
        folds *= 2
    elif mode == "extra":
        folds.append(((2018,), 2020))
    else:
        folds = []
    selected = rows[:3] if mode != "extra" else rows[:2]
    if mode == "extra":
        # A corrupted fold labels a training season as an OOF season.
        folds = [((2018,), 2019), ((2019,), 2018)]
    monkeypatch.setattr(e, "expanding_season_folds", lambda seasons: tuple(folds))
    with pytest.raises(ValueError):
        e.evaluate_walk_forward(selected, [r["season"] for r in selected])


def test_pooled_hand_metrics():
    p = predictions()
    result = e.aggregate_predictions(p)
    assert result["games"] == 3
    assert result["control"]["mae"] == pytest.approx(7 / 3)
    assert result["control"]["rmse"] == pytest.approx(np.sqrt(25 / 3))
    assert result["treatment"]["mae"] == pytest.approx(5 / 3)
    assert result["treatment"]["rmse"] == pytest.approx(np.sqrt(9 / 3))
    assert result["mae_improvement"] == pytest.approx(2 / 3)
    assert result["rmse_improvement"] > 0
    # Unequal fold populations cannot be averaged without weighting.
    assert result["control"]["mae"] != np.mean(
        [
            e.aggregate_predictions(p[:1])["control"]["mae"],
            e.aggregate_predictions(p[1:])["control"]["mae"],
        ]
    )
    worse = e.paired_metrics([0, 0], [1, 1], [3, 3])
    assert worse["mae_improvement"] == -2 and worse["rmse_improvement"] == -2


@pytest.mark.parametrize("function", [e.aggregate_predictions, e.paired_bootstrap])
@pytest.mark.parametrize("mode", ["empty", "duplicate"])
def test_invalid_population(function, mode):
    p = [] if mode == "empty" else [predictions()[0]] * 2
    with pytest.raises(ValueError):
        function(p)


@pytest.mark.parametrize("value", [None, True, "1", np.nan, np.inf, -np.inf, 1e308])
def test_bootstrap_bad_errors(value):
    p = predictions()
    p[0]["control_error"] = value
    with pytest.raises(ValueError):
        e.paired_bootstrap(p)


@pytest.mark.parametrize(
    "field",
    [
        "actual_home_margin",
        "control_predicted_home_margin",
        "treatment_predicted_home_margin",
        "control_error",
    ],
)
@pytest.mark.parametrize("value", [np.nan, np.inf, "bad"])
def test_aggregate_bad_values(field, value):
    p = predictions()
    p[0][field] = value
    with pytest.raises(ValueError):
        e.aggregate_predictions(p)


def test_independent_common_index_bootstrap(monkeypatch):
    monkeypatch.setattr(e, "BOOTSTRAP_RESAMPLES", 503)
    result = e.paired_bootstrap(predictions())
    assert result == e.paired_bootstrap(predictions())
    assert result["resamples"] == 503 and result["seed"] == 42
    assert result["confidence_level"] == 0.95 and result["method"] == "paired game-level percentile"
    # Explicit hand-derived vectors, independently resampled in a single call.
    differences = np.array([[2.0, 8.0], [2.0, 12.0], [-2.0, -4.0]])
    indices = np.random.default_rng(42).integers(0, 3, size=(503, 3))
    samples = differences[indices].mean(axis=1)
    for i, name in enumerate(("mae", "mean_squared_error")):
        assert result[name]["observed_mean_improvement"] == differences[:, i].mean()
        assert result[name]["bootstrap_mean_improvement"] == samples[:, i].mean()
        np.testing.assert_array_equal(
            result[name]["ci_95"], np.percentile(samples[:, i], [2.5, 97.5])
        )
        assert len(result[name]["ci_95"]) == 2
        assert np.isfinite(result[name]["ci_95"]).all()
        assert result[name]["ci_95"][0] <= result[name]["ci_95"][1]
    assert "rmse" not in result and "mean_improvement" not in result["mae"]


def good_metrics():
    return dict(
        aggregate_oof=dict(mae_improvement=1.0, rmse_improvement=2.0),
        bootstrap=dict(mae=dict(ci_95=[0.1, 2.0]), mean_squared_error=dict(ci_95=[0.2, 3.0])),
        season_direction=dict(mae_treatment_better=0, rmse_treatment_better=0),
    )


def test_promotion_primary_only():
    metrics = good_metrics()
    assessment = e.promotion_assessment(metrics, COHORTS["primary"])
    assert assessment["eligible"] is True and len(assessment["conditions"]) == 4
    assert all(c["passed"] for c in assessment["conditions"])
    for cohort in (COHORTS["sensitivity"], SimpleNamespace(name="unknown")):
        result = e.promotion_assessment(metrics, cohort)
        assert result["eligible"] is False and result["promotion_authorized"] is False
        assert "Non-promotional" in result["interpretation"]


@pytest.mark.parametrize("condition", range(4))
@pytest.mark.parametrize("value", [0.0, -1.0, -1e-100])
def test_each_strict_gate_condition(condition, value):
    metrics = good_metrics()
    if condition < 2:
        metrics["aggregate_oof"][("mae_improvement", "rmse_improvement")[condition]] = value
    else:
        metrics["bootstrap"][("mae", "mean_squared_error")[condition - 2]]["ci_95"][0] = value
    assessment = e.promotion_assessment(metrics, COHORTS["primary"])
    assert assessment["eligible"] is False
    assert [c["passed"] for c in assessment["conditions"]].count(False) == 1


def test_gate_no_rounding_or_direction():
    metrics = good_metrics()
    metrics["aggregate_oof"]["mae_improvement"] = 1e-100
    assert e.promotion_assessment(metrics, COHORTS["primary"])["eligible"] is True


def test_transformed_counts_follow_later_training_missingness(rows, monkeypatch):
    selected = deepcopy(rows[:3])
    # The fixture already has one always-missing Matrix column. A different
    # Matrix column and one nullable QB predictor first become missing in 2019.
    from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation.definitions import (
        CONTROL_COLUMNS,
    )

    selected[1][CONTROL_COLUMNS[1]] = None
    selected[1]["home_qb1_prior_team_games"] = None
    pipelines = []

    def capture_pipeline():
        pipeline = build_pipeline()
        pipelines.append(pipeline)
        return pipeline

    monkeypatch.setattr(e, "build_pipeline", capture_pipeline)
    metrics, _ = e.evaluate_walk_forward(selected, [2018, 2019, 2020])
    # Test-only missingness in 2019 cannot affect the first fit. Once 2019
    # enters training, CONTROL gains one indicator and TREATMENT gains two.
    expected = ((121, 169), (122, 171))
    for index, (control_count, treatment_count) in enumerate(expected):
        fold = metrics["folds"][index]
        for arm, name, count in ((0, "control", control_count), (1, "treatment", treatment_count)):
            fitted = pipelines[index * 2 + arm]
            assert fitted["ridge"].n_features_in_ == count
            assert fold[f"{name}_transformed_feature_count"] == count
        assert fold["control_raw_feature_count"] == 120
        assert fold["treatment_raw_feature_count"] == 168
    assert len(pipelines) == 4


def test_duplicate_oof_guard_with_complete_valid_folds(rows, monkeypatch):
    # Both repetitions have valid chronology and cover the full expected OOF
    # set; only multiplicity is wrong, so a set-only membership check would pass.
    monkeypatch.setattr(e, "expanding_season_folds", lambda seasons: (
        ((2018,), 2019), ((2018,), 2019),
    ))
    with pytest.raises(ValueError, match="^OOF population differs from expected temporal folds$"):
        e.evaluate_walk_forward(rows[:2], [2018, 2019])


def test_extra_oof_guard_after_valid_prediction_stage(rows, monkeypatch):
    import builtins

    produced_ids = []

    def inject_extra_record(*iterables, strict=False):
        # Alter only record emission, after valid paired model predictions.
        # Keep the real test game and append a distinct unexpected ID, without
        # modifying input rows, folds, lengths, or any expected OOF member.
        records = list(builtins.zip(*iterables, strict=strict))
        for record in records:
            produced_ids.append(record[0]["game_id"])
            yield record
        row, actual, control, treatment = records[-1]
        extra = dict(row, game_id=999999)
        produced_ids.append(extra["game_id"])
        yield extra, actual, control, treatment

    monkeypatch.setattr(e, "zip", inject_extra_record, raising=False)
    with pytest.raises(ValueError, match="^OOF population differs from expected temporal folds$"):
        e.evaluate_walk_forward(rows[:2], [2018, 2019])
    assert produced_ids == [2019, 999999]
    assert len(set(produced_ids)) == len(produced_ids)


def test_walk_forward_preserves_input_rows_and_semantic_null(rows):
    selected = deepcopy(rows[:3])
    selected[1]["home_qb1_prior_team_games"] = None
    before = deepcopy(selected)
    e.evaluate_walk_forward(selected, [2018, 2019, 2020])
    assert selected == before
    assert selected[1]["home_qb1_prior_team_games"] is None
