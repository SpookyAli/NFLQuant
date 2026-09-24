"""Synthetic persistence, report, final-fit, and CLI checks; no database needed."""

import copy
import csv
import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.spread_home_margin.dataset import training_data_fingerprint
from nfl_quant.models.spread_home_margin_nonlinear import artifact, evaluation, runner
from nfl_quant.models.spread_home_margin_nonlinear.definitions import (
    PREDICTION_COLUMNS,
)


@pytest.fixture
def synthetic_run(tmp_path, nonlinear_rows):
    return runner.run_nonlinear_from_rows(
        nonlinear_rows,
        [2018, 2019, 2020],
        output_dir=tmp_path / "reports",
        artifact_dir=tmp_path / "artifacts",
    )


def test_roundtrip_target_free_and_reports(synthetic_run, nonlinear_rows):
    result = synthetic_run
    saved = artifact.load_artifact(result.artifact_path)
    assert saved["feature_columns"] == tuple(MODEL_FEATURE_COLUMNS)
    assert [
        saved[k]
        for k in (
            "raw_feature_count",
            "fitted_transformed_feature_count",
        )
    ] == [120, 121]
    assert saved["training_data_fingerprint"] == training_data_fingerprint(nonlinear_rows)
    inputs = [{name: row[name] for name in MODEL_FEATURE_COLUMNS} for row in nonlinear_rows]
    predictions = artifact.predict_home_margins(saved, inputs)
    assert np.isfinite(predictions).all()
    assert predictions == artifact.predict_home_margins(saved, nonlinear_rows)
    assert artifact.predict_home_margins(saved, []) == []
    assert len(list(result.artifact_path.parent.glob("*.joblib"))) == 1
    metrics = json.loads(result.metrics_path.read_text())
    manifest = json.loads(result.manifest_path.read_text())
    comparison = json.loads(result.comparison_path.read_text())
    assert metrics == result.metrics
    assert manifest["feature_columns"] == list(MODEL_FEATURE_COLUMNS)
    assert manifest["training_rows"] == 9
    assert "fitted_pipeline" not in manifest
    assert comparison["hgb"]["mae"] == metrics["aggregate_oof"]["mae"]
    assert comparison["v1"]["mae"] == metrics["aggregate_oof"]["v1_mae"]
    assert comparison["benchmark"]["rmse"] == metrics["aggregate_oof"]["benchmark_rmse"]
    assert len(comparison["per_season"]) == 2
    with result.predictions_path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        assert tuple(reader.fieldnames) == PREDICTION_COLUMNS
        rows = list(reader)
    assert len(rows) == 6
    assert rows == sorted(rows, key=lambda row: (row["kickoff_at"], int(row["game_id"])))
    for row in rows:
        for model in ("v1", "hgb"):
            error = float(row[f"predicted_home_margin_{model}"]) - float(row["actual_home_margin"])
            assert float(row[f"error_{model}"]) == pytest.approx(error)
            assert float(row[f"absolute_error_{model}"]) == pytest.approx(abs(error))
            assert float(row[f"squared_error_{model}"]) == pytest.approx(error**2)


@pytest.mark.parametrize(
    "field",
    [
        "model_version",
        "matrix_version",
        "target_name",
        "feature_columns",
        "raw_feature_count",
        "hgb_parameters",
        "fitted_transformed_feature_count",
    ],
)
def test_reject_incompatible_metadata(synthetic_run, field):
    saved = artifact.load_artifact(synthetic_run.artifact_path)
    value = saved[field]
    saved[field] = tuple(reversed(value)) if isinstance(value, tuple) else "incompatible"
    with pytest.raises(ValueError):
        artifact.validate_artifact(saved)


@pytest.mark.parametrize(
    "mutation",
    ["order", "parameters", "imputer", "dimension", "scaler", "raw_dimension", "early_stopping"],
)
def test_reject_pipeline_changes(synthetic_run, mutation):
    saved = artifact.load_artifact(synthetic_run.artifact_path)
    pipeline = saved["fitted_pipeline"]
    if mutation == "order":
        pipeline.steps[1:3] = reversed(pipeline.steps[1:3])
    elif mutation == "parameters":
        pipeline.named_steps["hgb"].max_iter = 1
    elif mutation == "imputer":
        pipeline.named_steps["imputer"].strategy = "mean"
    elif mutation == "scaler":
        pipeline.named_steps["scaler"].with_mean = False
    elif mutation == "raw_dimension":
        pipeline.named_steps["imputer"].n_features_in_ = 119
    elif mutation == "early_stopping":
        pipeline.named_steps["hgb"].early_stopping = True
    else:
        pipeline.named_steps["hgb"].n_features_in_ += 1
    with pytest.raises(ValueError):
        artifact.validate_artifact(saved)


def test_fresh_final_fit_occurs_after_both_fold_models(monkeypatch, tmp_path, nonlinear_rows):
    events, instances = [], []
    hgb_factory, v1_factory = runner.build_pipeline, evaluation.build_v1_pipeline

    def factory(name, base):
        pipeline = base()
        original_fit = pipeline.fit
        instances.append(pipeline)

        def fit(x, y):
            events.append((name, len(y)))
            return original_fit(x, y)

        pipeline.fit = fit
        return pipeline

    monkeypatch.setattr(evaluation, "build_pipeline", lambda: factory("hgb", hgb_factory))
    monkeypatch.setattr(evaluation, "build_v1_pipeline", lambda: factory("v1", v1_factory))
    monkeypatch.setattr(runner, "build_pipeline", lambda: factory("final", hgb_factory))
    monkeypatch.setattr(runner, "save_artifact", lambda *args: None)
    runner.run_nonlinear_from_rows(nonlinear_rows, [2018, 2019, 2020], output_dir=tmp_path)
    assert events == [("hgb", 3), ("v1", 3), ("hgb", 6), ("v1", 6), ("final", 9)]
    assert len({id(p) for p in instances}) == 5


def test_failed_evaluation_never_refits_or_writes(monkeypatch, tmp_path, nonlinear_rows):
    factory = MagicMock()
    monkeypatch.setattr(runner, "build_pipeline", factory)
    with pytest.raises(ValueError):
        runner.run_nonlinear_from_rows(
            nonlinear_rows, [2018, 2021], output_dir=tmp_path / "reports"
        )
    factory.assert_not_called()
    assert not (tmp_path / "reports").exists()


def test_readonly_snapshot_closes_before_training(monkeypatch, nonlinear_rows):
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.return_value = connection
    monkeypatch.setattr(
        runner, "load_training_rows", lambda conn, seasons: copy.deepcopy(nonlinear_rows)
    )

    def train(rows, seasons, **kwargs):
        engine.connect.return_value.__exit__.assert_called_once()
        assert rows == nonlinear_rows
        return "done"

    monkeypatch.setattr(runner, "run_nonlinear_from_rows", train)
    assert runner.run_spread_home_margin_nonlinear(engine, [2018, 2019, 2020]) == "done"
    connection.execution_options.assert_called_once_with(isolation_level="REPEATABLE READ")
    assert str(connection.execute.call_args.args[0]) == "SET TRANSACTION READ ONLY"


def test_cli_defaults_summary_and_no_alpha(monkeypatch, capsys, synthetic_run):
    root = Path(__file__).resolve().parents[3]
    spec = importlib.util.spec_from_file_location(
        "hgb_cli", root / "scripts/modeling/run_spread_home_margin_nonlinear_v1.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr("sys.argv", ["run_spread_home_margin_nonlinear.py"])
    args = module.parse_args()
    assert args.seasons == list(range(2018, 2026))
    assert (
        str(args.output_dir).replace("\\", "/") == "outputs/models/spread_home_margin_nonlinear_v1"
    )
    engine = MagicMock()
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    monkeypatch.setattr(module, "run_spread_home_margin_nonlinear", lambda *a, **kw: synthetic_run)
    module.main()
    output = capsys.readouterr().out
    for label in (
        "SPREAD NONLINEAR BASELINE V1",
        "HGB OOF MAE",
        "V1 OOF MAE",
        "MAE improvement",
        "Benchmark RMSE",
        "Artifact:",
        "Comparison:",
        "Manifest:",
    ):
        assert label in output
    engine.dispose.assert_called_once()
    monkeypatch.setattr("sys.argv", ["run_spread_home_margin_nonlinear.py", "--alpha", "1"])
    with pytest.raises(SystemExit):
        module.parse_args()
