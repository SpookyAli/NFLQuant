"""Synthetic output and mocked snapshot contracts."""

import csv
import json
from contextlib import contextmanager
from copy import deepcopy
from unittest.mock import Mock

import pytest

from nfl_quant.models.spread_home_margin_elo_context_ablation import runner as r
from nfl_quant.models.spread_home_margin_elo_context_ablation.definitions import (
    COHORTS,
    CONTROL_COLUMNS,
    ELO_CONTEXT_COLUMNS,
    PREDICTION_COLUMNS,
    TREATMENT_COLUMNS,
)
from tests.models.elo_context_ablation.test_evaluation import joined_rows


def source_rows(population):
    matrix = joined_rows(population)
    elo = []
    for game in matrix:
        for original in population[1]:
            row = deepcopy(original)
            row.update(
                game_id=game["game_id"], season=game["season"], target_kickoff_at=game["kickoff_at"]
            )
            elo.append(row)
        del game["home_pregame_elo_rating"]
        del game["away_pregame_elo_rating"]
    return matrix, elo


def test_outputs_manifest_and_fingerprint(population, tmp_path, monkeypatch):
    sources = source_rows(population)
    fingerprint = Mock(wraps=r.experiment_fingerprint)
    monkeypatch.setattr(r, "experiment_fingerprint", fingerprint)
    result = r.run_from_rows(*sources, output_dir=tmp_path)
    directory = tmp_path / COHORTS["primary"].name
    assert {p.name for p in directory.iterdir()} == {
        "metrics.json",
        "manifest.json",
        "walk_forward_predictions.csv",
    }
    metrics, manifest = result["metrics"], result["manifest"]
    for name in ("metrics", "manifest"):
        assert json.loads((directory / f"{name}.json").read_text(encoding="utf-8")) == result[name]
    with (directory / "walk_forward_predictions.csv").open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == list(PREDICTION_COLUMNS)
        records = list(reader)
    assert len(records) == 14
    assert all(row["kickoff_at"].endswith("+00:00") for row in records)
    fingerprint.assert_called_once()
    args = fingerprint.call_args.args
    assert args[1] == tuple(range(2018, 2026))
    assert len(args[0]) == 16
    assert all("home_elo_source_fingerprint" in row for row in args[0])
    assert manifest["experiment_data_fingerprint"] == r.experiment_fingerprint(*args)
    assert manifest["control_raw_feature_count"] == 120
    assert manifest["treatment_raw_feature_count"] == 122
    assert manifest["control_feature_columns"] == list(CONTROL_COLUMNS)
    assert manifest["elo_context_feature_columns"] == list(ELO_CONTEXT_COLUMNS)
    assert manifest["treatment_feature_columns"] == list(TREATMENT_COLUMNS)
    assert manifest["requested_seasons"] == list(range(2018, 2026))
    assert manifest["oof_test_seasons"] == list(range(2019, 2026))
    assert manifest["oof_game_count"] == 14
    assert manifest["bootstrap_resamples"] == 20_000
    assert manifest["bootstrap_seed"] == 42
    assert manifest["confidence_level"] == 0.95
    assert manifest["bootstrap_method"] == "paired game-level percentile"
    assert manifest["baseline_model_version"] == "spread_home_margin_ridge_v1"
    assert manifest["matrix_version"] == "game_matrix_v1"
    assert manifest["elo_context_version"] == "team_game_elo_context_v1"
    assert manifest["target"] == "target_home_margin"
    assert manifest["ridge_alpha"] == 10.0
    assert manifest["solver"] == "svd"
    assert manifest["preprocessing"] == {
        "imputer": {"strategy": "median", "add_indicator": True, "keep_empty_features": True},
        "scaler": "StandardScaler",
        "fit_scope": "training fold only",
    }
    assert manifest["cold_start_policy"]["cold_start_rating"] == 1500.0
    for key in (
        "cold_starts_excluded",
        "cold_start_indicator_added",
        "games_prior_predictor",
        "season_games_prior_predictor",
    ):
        assert manifest["cold_start_policy"][key] is False
    assert len(manifest["fold_shapes"]) == 7
    assert all(set(fold) == set(r.FOLD_SHAPE_FIELDS) for fold in manifest["fold_shapes"])
    assert manifest["population_summary"]["matrix_games"] == 16
    assert manifest["python_version"]
    assert set(manifest["library_versions"]) == {"numpy", "scikit-learn", "scipy", "joblib"}
    assert manifest["promotion_assessment"] == metrics["promotion_assessment"]
    assert manifest["promotion_policy"]["automatic_promotion"] is False
    assert len(manifest["promotion_policy"]["required_conditions"]) == 4
    assert metrics["cohort_name"] == "primary_canonical_chronology"
    assert metrics["cohort_temporal_standard"] == COHORTS["primary"].temporal_standard
    assert metrics["experiment_version"] == manifest["experiment_version"] == r.EXPERIMENT_VERSION
    assert "positive = CONTROL" in metrics["improvement_convention"]
    serialized = json.dumps(result, allow_nan=False)
    for forbidden in ("database_url", "created_at", "updated_at"):
        assert forbidden not in serialized
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    assert r.run_from_rows(*sources, output_dir=tmp_path) == result
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == before


@pytest.mark.parametrize("bad", ["metrics", "manifest", "csv", "naive", "nonfinite_csv"])
def test_serialization_before_filesystem(population, tmp_path, bad):
    metrics, predictions = r.evaluate_walk_forward(joined_rows(population), range(2018, 2026))
    manifest = {}
    if bad == "metrics":
        metrics["invalid"] = float("nan")
    elif bad == "manifest":
        manifest["invalid"] = object()
    elif bad == "csv":
        del predictions[0]["home_team_id"]
    elif bad == "naive":
        predictions[0]["kickoff_at"] = predictions[0]["kickoff_at"].replace(tzinfo=None)
    else:
        predictions[0]["control_error"] = float("inf")
    directory = tmp_path / "must-not-exist"
    with pytest.raises((ValueError, TypeError, KeyError)):
        r.write_outputs(directory, metrics, manifest, predictions)
    assert not directory.exists()


def test_single_snapshot_order(tmp_path, monkeypatch):
    events = []
    connection = Mock()
    engine = Mock()

    @contextmanager
    def connect():
        events.append("connect")
        yield connection
        events.append("close")

    @contextmanager
    def begin():
        events.append("begin")
        yield
        events.append("end")

    engine.connect.side_effect = connect
    connection.begin.side_effect = begin

    def options(**kwargs):
        assert kwargs == {"isolation_level": "REPEATABLE READ"}
        events.append("isolation")
        return connection

    connection.execution_options.side_effect = options

    def execute(statement):
        assert str(statement) == "SET TRANSACTION READ ONLY"
        events.append("read_only")

    connection.execute.side_effect = execute
    matrix, elo = object(), object()

    def loader(name, result):
        def load(conn, seasons):
            assert conn is connection
            assert seasons == tuple(range(2018, 2026))
            events.append(name)
            return result

        return Mock(side_effect=load)

    ml, el = loader("matrix", matrix), loader("elo", elo)
    monkeypatch.setattr(r, "load_training_rows", ml)
    monkeypatch.setattr(r, "load_elo_context_rows", el)

    def run(m, e, **kwargs):
        assert m is matrix and e is elo
        assert kwargs == {"output_dir": tmp_path}
        events.append("evaluate")
        return "result"

    monkeypatch.setattr(r, "run_from_rows", run)
    assert r.run_ablation(engine, output_dir=tmp_path) == "result"
    assert events == [
        "connect",
        "isolation",
        "begin",
        "read_only",
        "matrix",
        "elo",
        "end",
        "close",
        "evaluate",
    ]
    engine.connect.assert_called_once()
    connection.begin.assert_called_once()
    connection.execute.assert_called_once()
    ml.assert_called_once()
    el.assert_called_once()
    engine.dispose.assert_not_called()
