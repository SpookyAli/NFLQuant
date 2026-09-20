"""Separate reproducible evidence outputs and one read-only database snapshot."""

import csv
import json
from copy import deepcopy
from unittest.mock import MagicMock

import pytest

from nfl_quant.models.spread_home_margin_availability_ablation import runner
from nfl_quant.models.spread_home_margin_availability_ablation.definitions import (
    AVAILABILITY_COLUMNS,
    CONTROL_COLUMNS,
    EXCLUSION_COLUMNS,
    PREDICTION_COLUMNS,
    TREATMENT_COLUMNS,
)


def test_separate_outputs_contracts_and_exclusions(source_rows, tmp_path):
    matrix, availability = deepcopy(source_rows)
    availability[0].update(coverage_status="missing_source", source_time_basis="missing_source")
    results = runner.run_from_rows(matrix, availability, output_dir=tmp_path)
    assert set(results) == {"primary_strict", "sensitivity_2025_backfill"}
    assert {p.name for p in tmp_path.iterdir()} == set(results)
    for name, result in results.items():
        directory = tmp_path / name
        assert {p.name for p in directory.iterdir()} == {
            "metrics.json",
            "manifest.json",
            "walk_forward_predictions.csv",
            "exclusions.csv",
        }  # No joblib/model artifact.
        manifest = json.loads((directory / "manifest.json").read_text())
        assert manifest == result["manifest"]
        assert manifest["control_raw_feature_count"] == 120
        assert manifest["treatment_raw_feature_count"] == 138
        assert manifest["control_feature_columns"] == list(CONTROL_COLUMNS)
        assert manifest["availability_feature_columns"] == list(AVAILABILITY_COLUMNS)
        assert manifest["treatment_feature_columns"] == list(TREATMENT_COLUMNS)
        assert manifest["excluded_games_by_season"]["2018"] == 1
        assert manifest["eligible_games_by_season"]["2018"] == 2
        assert manifest["bootstrap_resamples"] == 20_000 and manifest["bootstrap_seed"] == 42
        assert set(manifest["library_versions"]) == {"numpy", "scikit-learn", "scipy", "joblib"}
        assert not manifest["promotion_policy"]["automatic_promotion"]
        assert not manifest["promotion_policy"]["sensitivity_can_rescue_primary"]
        assert len(manifest["promotion_policy"]["required_conditions"]) == 4
        with (directory / "exclusions.csv").open(newline="") as handle:
            reader = csv.DictReader(handle)
            assert tuple(reader.fieldnames) == EXCLUSION_COLUMNS
            excluded = list(reader)
            assert len(excluded) == 1 and excluded[0]["reason"] == "missing_source"
        with (directory / "walk_forward_predictions.csv").open(newline="") as handle:
            reader = csv.DictReader(handle)
            assert tuple(reader.fieldnames) == PREDICTION_COLUMNS
            assert len(list(reader)) == manifest["oof_game_count"]
    assert results["primary_strict"]["manifest"]["oof_test_seasons"] == list(range(2019, 2025))
    sensitivity = results["sensitivity_2025_backfill"]["manifest"]
    assert sensitivity["oof_test_seasons"] == list(range(2019, 2026))
    assert sensitivity["cohort_temporal_standard"] == "non_strict_week_aligned_sensitivity"


def test_invalid_input_writes_no_reports(source_rows, tmp_path):
    matrix, availability = source_rows
    destination = tmp_path / "failed"
    with pytest.raises(ValueError, match="missing/duplicate"):
        runner.run_from_rows(matrix, availability[:-1], output_dir=destination)
    assert not destination.exists()


@pytest.mark.parametrize("choice,last", [("primary", 2024), ("sensitivity", 2025), ("all", 2025)])
def test_one_readonly_repeatable_snapshot_closed_before_fitting(
    choice, last, monkeypatch, source_rows, tmp_path
):
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.return_value = connection
    events = []
    connection.execute.side_effect = lambda sql: events.append(str(sql))

    def load_matrix(conn, seasons):
        assert conn is connection and seasons == list(range(2018, last + 1))
        assert events == ["SET TRANSACTION READ ONLY"]
        return source_rows[0]

    def load_availability(conn, seasons):
        assert conn is connection and seasons == list(range(2018, last + 1))
        return source_rows[1]

    monkeypatch.setattr(runner, "load_training_rows", load_matrix)
    monkeypatch.setattr(runner, "load_availability_rows", load_availability)

    def evaluate(*args, **kwargs):
        engine.connect.return_value.__exit__.assert_called_once()
        connection.begin.return_value.__exit__.assert_called_once()
        assert kwargs["cohort"] == choice
        return "done"

    monkeypatch.setattr(runner, "run_from_rows", evaluate)
    assert runner.run_ablation(engine, cohort=choice, output_dir=tmp_path) == "done"
    engine.connect.assert_called_once()
    connection.execution_options.assert_called_once_with(isolation_level="REPEATABLE READ")
    connection.begin.assert_called_once()


def test_loader_sql_reads_exact_versions_only():
    from nfl_quant.models.spread_home_margin_availability_ablation.dataset import (
        LOAD_AVAILABILITY_SQL,
        load_availability_rows,
    )

    connection = MagicMock()
    connection.execute.return_value.mappings.return_value = []
    assert load_availability_rows(connection, [2018]) == []
    params = connection.execute.call_args.args[1]
    assert params["matrix_version"] == "game_matrix_v1"
    assert params["availability_version"] == "team_game_availability_v1"
    assert "SELECT a.*" in str(LOAD_AVAILABILITY_SQL)
    assert "INSERT" not in str(LOAD_AVAILABILITY_SQL)


def test_invalid_cohort_never_connects():
    engine = MagicMock()
    with pytest.raises(ValueError, match="cohort"):
        runner.run_ablation(engine, cohort="posthoc")
    engine.connect.assert_not_called()
