"""Single read-only snapshot and separately validated cohort artifacts."""

import csv
import io
import json
import platform
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from sqlalchemy import text

from nfl_quant.models.spread_home_margin.dataset import load_training_rows
from nfl_quant.models.spread_home_margin.model import build_pipeline
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation.dataset import (
    experiment_fingerprint,
    load_game_venue_rows,
    load_pregame_context_rows,
    prepare_cohort,
)
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation.definitions import (
    ADDED_COLUMNS,
    BOOTSTRAP_CONFIDENCE_LEVEL,
    BOOTSTRAP_METHOD,
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
    CONTEXT_VERSION,
    CONTROL_COLUMNS,
    DEFAULT_OUTPUT_DIR,
    EXCLUSION_COLUMNS,
    EXPERIMENT_VERSION,
    GAME_MODEL_MATRIX_VERSION,
    GAME_VENUE_VERSION,
    PREDICTION_COLUMNS,
    TREATMENT_COLUMNS,
    requested_cohorts,
)
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation.evaluation import (
    evaluate_walk_forward,
    promotion_assessment,
)

FOLD_SHAPE_FIELDS = (
    "training_seasons",
    "test_season",
    "n_train",
    "n_test",
    "control_raw_feature_count",
    "treatment_raw_feature_count",
    "control_transformed_feature_count",
    "treatment_transformed_feature_count",
)


def _serialize_outputs(metrics, manifest, predictions, exclusions):
    """Render all four artifacts before touching the filesystem."""
    files = {
        f"{name}.json": json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"
        for name, payload in (("metrics", metrics), ("manifest", manifest))
    }
    for name, columns, records in (
        ("walk_forward_predictions", PREDICTION_COLUMNS, predictions),
        ("exclusions", EXCLUSION_COLUMNS, exclusions),
    ):
        handle = io.StringIO(newline="")
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in records:
            data = {field: row[field] for field in columns}
            if "kickoff_at" in data:
                kickoff = data["kickoff_at"]
                if not isinstance(kickoff, datetime) or kickoff.utcoffset() is None:
                    raise ValueError("Prediction kickoff must be timezone-aware")
                data["kickoff_at"] = kickoff.astimezone(UTC).isoformat()
            writer.writerow(data)
        files[f"{name}.csv"] = handle.getvalue()
    return files


def write_outputs(directory, metrics, manifest, predictions, exclusions):
    files = _serialize_outputs(metrics, manifest, predictions, exclusions)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        with (directory / name).open("w", encoding="utf-8", newline="") as handle:
            handle.write(content)


def _manifest(spec, rows, summary, metrics, predictions, assessment):
    pipeline = build_pipeline()  # Inspect frozen settings; never fit a production model.
    imputer, ridge = pipeline["imputer"], pipeline["ridge"]
    return {
        "experiment_version": EXPERIMENT_VERSION,
        "cohort_name": spec.name,
        "cohort_temporal_standard": spec.temporal_standard,
        "temporal_limitations": spec.temporal_limitations,
        "matrix_version": GAME_MODEL_MATRIX_VERSION,
        "integrated_context_version": CONTEXT_VERSION,
        "game_venue_version": GAME_VENUE_VERSION,
        "control_raw_feature_count": len(CONTROL_COLUMNS),
        "added_context_feature_count": len(ADDED_COLUMNS),
        "treatment_raw_feature_count": len(TREATMENT_COLUMNS),
        "control_feature_columns": list(CONTROL_COLUMNS),
        "added_feature_columns": list(ADDED_COLUMNS),
        "treatment_feature_columns": list(TREATMENT_COLUMNS),
        "ridge_alpha": ridge.alpha,
        "solver": ridge.solver,
        "preprocessing": {
            "imputer": {
                "strategy": imputer.strategy,
                "add_indicator": imputer.add_indicator,
                "keep_empty_features": imputer.keep_empty_features,
            },
            "scaler": type(pipeline["scaler"]).__name__,
            "fit_scope": "training fold only",
        },
        "requested_seasons": list(spec.seasons),
        "oof_test_seasons": list(spec.seasons[1:]),
        "oof_game_count": len(predictions),
        **summary,
        "fold_shapes": [
            {field: fold[field] for field in FOLD_SHAPE_FIELDS} for fold in metrics["folds"]
        ],
        "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "confidence_level": BOOTSTRAP_CONFIDENCE_LEVEL,
        "method": BOOTSTRAP_METHOD,
        "experiment_data_fingerprint": experiment_fingerprint(rows, spec),
        "python_version": platform.python_version(),
        "library_versions": {
            name: version(name) for name in ("numpy", "scikit-learn", "scipy", "joblib")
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
        "promotion_assessment": assessment,
    }


def run_from_rows(
    matrix_rows, context_rows, venue_rows, *, cohort="all", output_dir=DEFAULT_OUTPUT_DIR
):
    specs = requested_cohorts(cohort)
    prepared = [prepare_cohort(matrix_rows, context_rows, venue_rows, spec) for spec in specs]
    evaluated = [
        evaluate_walk_forward(rows, spec.seasons)
        for spec, (rows, _, _) in zip(specs, prepared, strict=True)
    ]
    assessments = [
        promotion_assessment(metrics, spec)
        for spec, (metrics, _) in zip(specs, evaluated, strict=True)
    ]
    payloads = {}
    for spec, (rows, exclusions, summary), (metrics, predictions), assessment in zip(
        specs,
        prepared,
        evaluated,
        assessments,
        strict=True,
    ):
        metrics = dict(
            metrics,
            experiment_version=EXPERIMENT_VERSION,
            cohort_name=spec.name,
            cohort_temporal_standard=spec.temporal_standard,
            improvement_convention="positive = CONTROL error - TREATMENT error",
            promotion_assessment=assessment,
        )
        manifest = _manifest(spec, rows, summary, metrics, predictions, assessment)
        payload = (metrics, manifest, predictions, exclusions)
        _serialize_outputs(*payload)  # Validate every cohort's serialization before any write.
        payloads[spec.name] = payload
    for name, payload in payloads.items():
        write_outputs(Path(output_dir) / name, *payload)
    return {
        name: {"metrics": payload[0], "manifest": payload[1]} for name, payload in payloads.items()
    }


def run_ablation(engine, *, cohort="all", output_dir=DEFAULT_OUTPUT_DIR):
    specs = requested_cohorts(cohort)
    seasons = sorted({season for spec in specs for season in spec.seasons})
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            matrix = load_training_rows(connection, seasons)
            context = load_pregame_context_rows(connection, seasons)
            venue = load_game_venue_rows(connection, seasons)
    return run_from_rows(matrix, context, venue, cohort=cohort, output_dir=output_dir)
