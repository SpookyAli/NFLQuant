"""One read-only snapshot, separate cohort reports, no final refit or model artifact."""

import csv
import json
import platform
from datetime import UTC
from importlib.metadata import version
from pathlib import Path

from sqlalchemy import text

from nfl_quant.models.game_feature_matrix.definitions import GAME_MODEL_MATRIX_VERSION
from nfl_quant.models.spread_home_margin.dataset import load_training_rows
from nfl_quant.models.spread_home_margin.definitions import RIDGE_ALPHA
from nfl_quant.models.spread_home_margin_availability_ablation.dataset import (
    experiment_fingerprint,
    load_availability_rows,
    prepare_cohort,
)
from nfl_quant.models.spread_home_margin_availability_ablation.definitions import (
    AVAILABILITY_COLUMNS,
    AVAILABILITY_VERSION,
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
    CONTROL_COLUMNS,
    DEFAULT_OUTPUT_DIR,
    EXCLUSION_COLUMNS,
    EXPERIMENT_VERSION,
    PREDICTION_COLUMNS,
    TREATMENT_COLUMNS,
    requested_cohorts,
)
from nfl_quant.models.spread_home_margin_availability_ablation.evaluation import (
    evaluate_walk_forward,
)


def write_outputs(directory, metrics, manifest, predictions, exclusions):
    directory.mkdir(parents=True, exist_ok=True)
    for name, data in (("metrics", metrics), ("manifest", manifest)):
        (directory / f"{name}.json").write_text(
            json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
        )
    for name, columns, records in (
        ("walk_forward_predictions", PREDICTION_COLUMNS, predictions),
        ("exclusions", EXCLUSION_COLUMNS, exclusions),
    ):
        with (directory / f"{name}.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns)
            writer.writeheader()
            for row in records:
                data = dict(row)
                if "kickoff_at" in data:
                    data["kickoff_at"] = data["kickoff_at"].astimezone(UTC).isoformat()
                writer.writerow(data)


def run_from_rows(matrix_rows, availability_rows, *, cohort="all", output_dir=DEFAULT_OUTPUT_DIR):
    results = {}
    # Validate and evaluate every requested cohort before creating any output files.
    for spec in requested_cohorts(cohort):
        rows, exclusions, summary = prepare_cohort(matrix_rows, availability_rows, spec)
        metrics, predictions = evaluate_walk_forward(rows, spec.seasons)
        metrics.update(
            experiment_version=EXPERIMENT_VERSION,
            cohort_name=spec.name,
            cohort_temporal_standard=spec.temporal_standard,
            improvement_convention="positive = CONTROL error - TREATMENT error",
        )
        manifest = {
            "experiment_version": EXPERIMENT_VERSION,
            "cohort_name": spec.name,
            "cohort_temporal_standard": spec.temporal_standard,
            "matrix_version": GAME_MODEL_MATRIX_VERSION,
            "availability_feature_version": AVAILABILITY_VERSION,
            "control_raw_feature_count": len(CONTROL_COLUMNS),
            "treatment_raw_feature_count": len(TREATMENT_COLUMNS),
            "control_feature_columns": list(CONTROL_COLUMNS),
            "availability_feature_columns": list(AVAILABILITY_COLUMNS),
            "treatment_feature_columns": list(TREATMENT_COLUMNS),
            "ridge_alpha": RIDGE_ALPHA,
            "solver": "svd",
            "preprocessing": {
                "imputer": {
                    "strategy": "median",
                    "add_indicator": True,
                    "keep_empty_features": True,
                },
                "scaler": "StandardScaler",
                "fit_scope": "training fold only",
            },
            "requested_seasons": list(spec.seasons),
            "oof_test_seasons": list(spec.seasons[1:]),
            "oof_game_count": len(predictions),
            **summary,
            "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
            "bootstrap_seed": BOOTSTRAP_SEED,
            "experiment_data_fingerprint": experiment_fingerprint(rows),
            "python_version": platform.python_version(),
            "library_versions": {
                n: version(n) for n in ("numpy", "scikit-learn", "scipy", "joblib")
            },
            "promotion_policy": {
                "automatic_promotion": False,
                "eligible_cohort": "primary_strict",
                "required_conditions": [
                    "aggregate MAE improvement > 0",
                    "aggregate RMSE improvement > 0",
                    "paired MAE-improvement 95% CI lower bound > 0",
                    "paired MSE-improvement 95% CI lower bound > 0",
                ],
                "sensitivity_can_rescue_primary": False,
            },
        }
        results[spec.name] = (metrics, manifest, predictions, exclusions)
    for name, result in results.items():
        write_outputs(Path(output_dir) / name, *result)
    return {name: {"metrics": result[0], "manifest": result[1]} for name, result in results.items()}


def run_ablation(engine, *, cohort="all", output_dir=DEFAULT_OUTPUT_DIR):
    specs = requested_cohorts(cohort)
    seasons = sorted({s for spec in specs for s in spec.seasons})
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            matrix_rows = load_training_rows(connection, seasons)
            availability_rows = load_availability_rows(connection, seasons)
    return run_from_rows(matrix_rows, availability_rows, cohort=cohort, output_dir=output_dir)
