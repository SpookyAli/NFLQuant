"""Synthetic end-to-end outputs, artifact compatibility, and read-only orchestration."""

import csv
import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock

import joblib
import pytest

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MODEL_FEATURE_COLUMNS,
)
from nfl_quant.models.spread_home_margin import evaluation, runner
from nfl_quant.models.spread_home_margin.artifact import load_artifact, predict_home_margins
from nfl_quant.models.spread_home_margin.definitions import (
    PREDICTION_COLUMNS,
    RIDGE_ALPHA,
    SPREAD_HOME_MARGIN_BASELINE_VERSION,
    SPREAD_TARGET,
)
from nfl_quant.models.spread_home_margin.model import build_pipeline


@pytest.fixture
def synthetic_run(tmp_path, spread_rows):
    return runner.run_baseline_from_rows(
        spread_rows,
        [2020, 2018, 2019],
        output_dir=tmp_path / "reports",
        artifact_dir=tmp_path / "artifacts",
    )


def test_artifact_and_label_free_inference(synthetic_run, spread_rows):
    artifact = load_artifact(synthetic_run.artifact_path)
    assert artifact["model_version"] == SPREAD_HOME_MARGIN_BASELINE_VERSION
    assert artifact["matrix_version"] == GAME_MODEL_MATRIX_VERSION
    assert artifact["target_name"] == SPREAD_TARGET
    assert artifact["feature_columns"] == MODEL_FEATURE_COLUMNS
    assert artifact["ridge_alpha"] == RIDGE_ALPHA
    assert artifact["training_rows"] == 9
    assert artifact["training_seasons"] == [2018, 2019, 2020]
    assert len(artifact["training_data_fingerprint"]) == 64
    assert {"numpy", "scikit-learn", "scipy", "joblib"} == set(artifact["library_versions"])
    rows = [{column: row[column] for column in MODEL_FEATURE_COLUMNS} for row in spread_rows]
    predictions = predict_home_margins(artifact, rows)
    assert len(predictions) == len(rows)
    assert all(isinstance(value, float) for value in predictions)
    assert predictions == predict_home_margins(load_artifact(synthetic_run.artifact_path), rows)
    assert predict_home_margins(artifact, []) == []


@pytest.mark.parametrize(
    "field, value",
    [
        ("model_version", "bad"),
        ("matrix_version", "bad"),
        ("feature_columns", ("bad",)),
        ("feature_columns", tuple(reversed(MODEL_FEATURE_COLUMNS))),
        ("target_name", "bad"),
        ("ridge_alpha", 1.0),
    ],
)
def test_incompatible_artifact_rejected(synthetic_run, tmp_path, field, value):
    artifact = load_artifact(synthetic_run.artifact_path)
    artifact[field] = value
    bad_path = tmp_path / "bad.joblib"
    joblib.dump(artifact, bad_path)
    with pytest.raises(ValueError, match="Incompatible"):
        load_artifact(bad_path)


def test_output_contract(synthetic_run, tmp_path):
    metrics = json.loads(synthetic_run.metrics_path.read_text())
    assert set(metrics) == {
        "model_version",
        "matrix_version",
        "target",
        "ridge_alpha",
        "feature_count",
        "requested_seasons",
        "folds",
        "aggregate_oof",
    }
    assert metrics["feature_count"] == 120
    assert metrics["aggregate_oof"]["games"] == 6
    manifest = json.loads(synthetic_run.manifest_path.read_text())
    assert manifest["target"] == SPREAD_TARGET
    assert manifest["feature_columns"] == list(MODEL_FEATURE_COLUMNS)
    assert manifest["training_rows"] == 9
    assert Path(manifest["artifact_path"]) == synthetic_run.artifact_path.resolve()
    assert "fitted_pipeline" not in manifest
    with synthetic_run.predictions_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        assert tuple(reader.fieldnames) == PREDICTION_COLUMNS
        predictions = list(reader)
    assert len(predictions) == 6
    assert [int(row["game_id"]) for row in predictions] == [4, 5, 6, 7, 8, 9]
    for row in predictions:
        error = float(row["predicted_home_margin"]) - float(row["actual_home_margin"])
        assert float(row["error"]) == pytest.approx(error)
        assert float(row["absolute_error"]) == pytest.approx(abs(error))
        assert float(row["squared_error"]) == pytest.approx(error**2)
    assert synthetic_run.artifact_path.is_relative_to(tmp_path)
    assert synthetic_run.metrics_path.is_relative_to(tmp_path)
    for path in (synthetic_run.metrics_path, synthetic_run.manifest_path):
        assert "database_url" not in path.read_text().lower()


def test_final_refit_is_separate_and_after_folds(monkeypatch, tmp_path, spread_rows):
    pipelines = []

    def fresh():
        pipeline = build_pipeline()
        pipelines.append(pipeline)
        return pipeline

    monkeypatch.setattr(evaluation, "build_pipeline", fresh)
    monkeypatch.setattr(runner, "build_pipeline", fresh)
    runner.run_baseline_from_rows(
        spread_rows,
        [2018, 2019, 2020],
        output_dir=tmp_path / "out",
        artifact_dir=tmp_path / "artifacts",
    )
    assert len(pipelines) == 3
    assert [p.named_steps["scaler"].n_samples_seen_ for p in pipelines] == [3, 6, 9]
    assert len({id(p) for p in pipelines}) == 3


def test_failed_evaluation_does_not_refit_or_write(monkeypatch, tmp_path, spread_rows):
    final_builder = MagicMock()
    monkeypatch.setattr(runner, "build_pipeline", final_builder)
    with pytest.raises(ValueError, match="No labeled"):
        runner.run_baseline_from_rows(
            spread_rows,
            [2018, 2021],
            output_dir=tmp_path / "out",
            artifact_dir=tmp_path / "artifacts",
        )
    final_builder.assert_not_called()
    assert not (tmp_path / "out").exists()


def test_database_wrapper_is_readonly_and_closes_before_training(monkeypatch, spread_rows):
    engine = MagicMock()
    monkeypatch.setattr(runner, "load_training_rows", MagicMock(return_value=spread_rows))

    def train(rows, seasons, **kwargs):
        engine.connect.return_value.__exit__.assert_called_once()
        assert rows is spread_rows
        assert seasons == (2018, 2019)
        return "result"

    monkeypatch.setattr(runner, "run_baseline_from_rows", train)
    assert runner.run_spread_home_margin_baseline(engine, [2019, 2018]) == "result"
    connection = engine.connect.return_value.__enter__.return_value.execution_options.return_value
    assert str(connection.execute.call_args.args[0]) == "SET TRANSACTION READ ONLY"


def test_cli_defaults_and_summary(monkeypatch, capsys, synthetic_run):
    path = (
        Path(__file__).resolve().parents[3]
        / "scripts"
        / "modeling"
        / "run_spread_home_margin_baseline_v1.py"
    )
    spec = importlib.util.spec_from_file_location("spread_cli", path)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.setattr("sys.argv", [str(path)])
    args = cli.parse_args()
    assert args.seasons == list(range(2018, 2026))
    assert not hasattr(args, "alpha")
    engine = MagicMock()
    monkeypatch.setattr(cli, "build_engine", lambda: engine)
    monkeypatch.setattr(
        cli, "run_spread_home_margin_baseline", MagicMock(return_value=synthetic_run)
    )
    cli.main()
    engine.dispose.assert_called_once()
    output = capsys.readouterr().out
    assert "Predictors:            120" in output
    assert "Ridge alpha:           10.0" in output
    assert "OOF MAE:" in output and "Benchmark RMSE:" in output
