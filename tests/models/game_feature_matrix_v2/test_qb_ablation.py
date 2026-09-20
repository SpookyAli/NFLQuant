"""Paired population, leakage, bootstrap, and experiment-only output contracts."""

import copy
import csv
import json
from datetime import UTC, datetime
from unittest.mock import MagicMock

import numpy as np
import pytest

from nfl_quant.models.game_feature_matrix.builder import build_matrix_row as build_v1
from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.game_feature_matrix_v2.builder import build_matrix_row
from nfl_quant.models.spread_home_margin import evaluation as v1_evaluation
from nfl_quant.models.spread_home_margin.model import build_pipeline
from nfl_quant.models.spread_home_margin_qb_ablation import dataset, evaluation, runner
from nfl_quant.models.spread_home_margin_qb_ablation.definitions import PREDICTION_COLUMNS


@pytest.fixture
def paired_rows(v2_source_factory):
    rows, reference = [], []
    for season in (2018, 2019, 2020):
        for index in range(3):
            source = v2_source_factory((season - 2018) * 3 + index + 1)
            source["game"].update(season=season, kickoff_at=datetime(season, 9, 1, tzinfo=UTC))
            for name in ("home", "away", "home_qb", "away_qb"):
                source[name]["target_kickoff_at"] = source["game"]["kickoff_at"]
            source["home"]["season_offense_epa_per_play"] = index / 10
            source["home_qb"]["qb1_prior_team_games"] = None if index == 1 else index + 1
            source["result"]["home_score"] = 20 + index
            rows.append(build_matrix_row(**source))
            reference.append(
                build_v1(**{k: source[k] for k in ("game", "home", "away", "result", "pair_count")})
            )
    return rows, reference


def test_paired_arrays_and_population_guards(paired_rows):
    rows, reference = paired_rows
    ordered = dataset.prepare_paired_rows(rows[::-1], reference, [2018, 2019, 2020])
    assert [r["game_id"] for r in ordered] == list(range(1, 10))
    control, qb = dataset.paired_arrays(ordered)
    assert control.shape == (9, 120) and qb.shape == (9, 132)
    np.testing.assert_array_equal(control, qb[:, :120])
    assert np.isnan(qb[:, 120:]).any()
    with pytest.raises(ValueError, match="populations"):
        dataset.prepare_paired_rows(rows[:-1], reference, [2018, 2019, 2020])
    rows[0]["home_qb1_prior_team_games"] = float("inf")
    with pytest.raises(ValueError, match="Infinite"):
        dataset.prepare_paired_rows(rows, reference, [2018, 2019, 2020])
    with pytest.raises(ValueError, match="V2"):
        dataset.paired_arrays(reference)


def test_folds_reference_identity_and_no_final_refit(monkeypatch, paired_rows, tmp_path):
    rows, reference = paired_rows
    original = v1_evaluation.evaluate_walk_forward(reference, [2018, 2019, 2020])
    pipelines = []

    def factory():
        p = build_pipeline()
        pipelines.append(p)
        return p

    monkeypatch.setattr(evaluation, "build_pipeline", factory)
    metrics, predictions = evaluation.evaluate_walk_forward(rows, reference, [2018, 2019, 2020])
    assert len({id(p) for p in pipelines}) == 4
    assert [p["imputer"].n_features_in_ for p in pipelines] == [120, 132, 120, 132]
    for actual, expected in zip(predictions, original.predictions, strict=True):
        assert actual["game_id"] == expected["game_id"]
        assert actual["control_predicted_home_margin"] == expected["predicted_home_margin"]
    assert metrics["aggregate_oof"]["games"] == 6
    assert evaluation.expanding_season_folds(range(2018, 2026))[-1] == (
        tuple(range(2018, 2025)),
        2025,
    )
    pipelines.clear()
    metrics, manifest = runner.run_from_rows(
        rows, reference, [2018, 2019, 2020], output_dir=tmp_path
    )
    assert len(pipelines) == 4  # two pipelines per fold; no final fit
    assert manifest["control_feature_count"] == 120
    assert manifest["treatment_raw_feature_count"] == 132
    assert manifest["bootstrap_resamples"] == 20000
    assert json.loads((tmp_path / "metrics.json").read_text()) == metrics
    assert {p.name for p in tmp_path.iterdir()} == {
        "metrics.json",
        "manifest.json",
        "walk_forward_predictions.csv",
    }
    with (tmp_path / "walk_forward_predictions.csv").open(newline="") as handle:
        reader = csv.DictReader(handle)
        assert tuple(reader.fieldnames) == PREDICTION_COLUMNS
        assert len(list(reader)) == 6


def test_train_only_preprocessing_test_labels_and_overlap(monkeypatch, paired_rows):
    rows, reference = copy.deepcopy(paired_rows)
    rows, reference = rows[:6], reference[:6]
    column = MODEL_FEATURE_COLUMNS[12]
    for a, b, value in zip(rows, reference, [2, None, 4, 1000, 2000, 3000], strict=True):
        a[column] = b[column] = value
    pipelines = []

    def factory():
        p = build_pipeline()
        pipelines.append(p)
        return p

    monkeypatch.setattr(evaluation, "build_pipeline", factory)
    _, first = evaluation.evaluate_walk_forward(rows, reference, [2018, 2019])
    for pipeline in pipelines:
        assert pipeline["imputer"].statistics_[12] == 3
        assert pipeline["scaler"].mean_[12] == 3
        assert pipeline["ridge"].alpha == 10 and pipeline["ridge"].solver == "svd"
    assert pipelines[1]["imputer"].statistics_[121] == 2
    assert pipelines[1]["scaler"].mean_[121] == 2
    for a, b in zip(rows[3:], reference[3:], strict=True):
        a["target_home_margin"] += 100
        b["target_home_margin"] += 100
    _, second = evaluation.evaluate_walk_forward(rows, reference, [2018, 2019])
    for a, b in zip(first, second, strict=True):
        assert a["control_predicted_home_margin"] == b["control_predicted_home_margin"]
        assert a["qb_predicted_home_margin"] == b["qb_predicted_home_margin"]
    for row in rows[3:]:
        row["home_qb1_prior_team_games"] = 10000
    evaluation.evaluate_walk_forward(rows, reference, [2018, 2019])
    assert pipelines[-1]["imputer"].statistics_[121] == 2
    assert pipelines[-1]["scaler"].mean_[121] == 2
    rows[0]["kickoff_at"] = reference[0]["kickoff_at"] = rows[-1]["kickoff_at"]
    with pytest.raises(ValueError, match="overlap"):
        evaluation.evaluate_walk_forward(rows, reference, [2018, 2019])


def test_bootstrap_exact_paired_seed_and_percentiles():
    rows = [
        {"game_id": i, "control_error": c, "qb_error": q}
        for i, (c, q) in enumerate(((3, 1), (-2, -4), (8, 2)))
    ]
    result = evaluation.paired_bootstrap(rows)
    assert result == evaluation.paired_bootstrap(rows)
    assert result["resamples"] == 20000 and result["seed"] == 42
    indices = np.random.default_rng(42).integers(0, 3, size=(20000, 3))
    for field, diffs in (
        ("mae", np.array([2, -2, 6])),
        ("mean_squared_error", np.array([8, -12, 60])),
    ):
        assert result[field]["mean_improvement"] == pytest.approx(diffs.mean())
        assert (
            result[field]["ci_95"]
            == np.percentile(diffs[indices].mean(axis=1), [2.5, 97.5]).tolist()
        )
    reversed_rows = [
        {**r, "control_error": r["qb_error"], "qb_error": r["control_error"]} for r in rows
    ]
    assert evaluation.paired_bootstrap(reversed_rows)["mae"]["mean_improvement"] < 0


def test_pooled_metrics_from_individual_games():
    rows = [
        {
            "game_id": i,
            "actual_home_margin": 0,
            "control_predicted_home_margin": 1,
            "qb_predicted_home_margin": value,
        }
        for i, value in enumerate((10, 0, 0, 0))
    ]
    pooled = evaluation.aggregate_predictions(rows)
    assert pooled["treatment"]["mae"] == 2.5
    assert pooled["treatment"]["rmse"] == 5
    assert pooled["mae_improvement"] == -1.5


def test_prediction_length_mismatch_and_population_failure_write_nothing(
    monkeypatch, paired_rows, tmp_path
):
    rows, reference = paired_rows

    def factory():
        pipeline = build_pipeline()
        pipeline.predict = lambda x: np.zeros(len(x) - 1)
        return pipeline

    monkeypatch.setattr(evaluation, "build_pipeline", factory)
    with pytest.raises(ValueError, match="prediction population"):
        evaluation.evaluate_walk_forward(rows, reference, [2018, 2019, 2020])
    destination = tmp_path / "failed_run"
    with pytest.raises(ValueError, match="populations"):
        runner.run_from_rows(rows[:-1], reference, [2018, 2019, 2020], output_dir=destination)
    assert not destination.exists()


def test_readonly_snapshot_closes_before_evaluation(monkeypatch, paired_rows):
    rows, reference = paired_rows
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.return_value = connection
    monkeypatch.setattr(
        runner, "load_v2", lambda c, season: [r for r in rows if r["season"] == season]
    )
    monkeypatch.setattr(
        runner, "load_v1", lambda c, season: [r for r in reference if r["season"] == season]
    )

    def run(*args, **kw):
        engine.connect.return_value.__exit__.assert_called_once()
        return "done"

    monkeypatch.setattr(runner, "run_from_rows", run)
    assert runner.run_ablation(engine, [2018, 2019, 2020]) == "done"
    assert str(connection.execute.call_args.args[0]) == "SET TRANSACTION READ ONLY"
