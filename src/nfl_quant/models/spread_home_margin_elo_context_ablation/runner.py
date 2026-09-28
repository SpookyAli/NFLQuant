"""One read-only snapshot, frozen primary evaluation, and validated output serialization."""

import csv
import io
import json
import platform
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from sqlalchemy import text

from nfl_quant.features.team_game_elo_context.definitions import INITIAL_RATING
from nfl_quant.models.game_feature_matrix.definitions import GAME_MODEL_MATRIX_VERSION
from nfl_quant.models.spread_home_margin.definitions import (
    RIDGE_ALPHA,
    SPREAD_HOME_MARGIN_BASELINE_VERSION,
    SPREAD_TARGET,
)
from nfl_quant.models.spread_home_margin.model import build_pipeline
from nfl_quant.models.spread_home_margin_elo_context_ablation.dataset import (
    experiment_fingerprint,
    load_elo_context_rows,
    load_training_rows,
    prepare_cohort,
)
from nfl_quant.models.spread_home_margin_elo_context_ablation.definitions import (
    BOOTSTRAP_CONFIDENCE_LEVEL,
    BOOTSTRAP_METHOD,
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
    COHORTS,
    CONTROL_COLUMNS,
    DEFAULT_OUTPUT_DIR,
    ELO_CONTEXT_COLUMNS,
    ELO_CONTEXT_VERSION,
    EXPERIMENT_VERSION,
    PREDICTION_COLUMNS,
    TREATMENT_COLUMNS,
)
from nfl_quant.models.spread_home_margin_elo_context_ablation.evaluation import (
    aggregate_predictions,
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


def _serialize_outputs(metrics, manifest, predictions):
    """Validate and render every byte before creating any directory or file."""
    files = {
        f"{name}.json": json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"
        for name, payload in (("metrics", metrics), ("manifest", manifest))
    }
    aggregate_predictions(predictions)
    handle = io.StringIO(newline="")
    writer = csv.DictWriter(handle, fieldnames=PREDICTION_COLUMNS)
    writer.writeheader()
    for row in predictions:
        if set(row) != set(PREDICTION_COLUMNS):
            raise ValueError("Prediction fields must match the frozen CSV contract")
        data = dict(row)
        kickoff = data["kickoff_at"]
        if not isinstance(kickoff, datetime) or kickoff.utcoffset() is None:
            raise ValueError("Prediction kickoff must be timezone-aware")
        data["kickoff_at"] = kickoff.astimezone(UTC).isoformat()
        writer.writerow(data)
    files["walk_forward_predictions.csv"] = handle.getvalue()
    return files


def write_outputs(directory, metrics, manifest, predictions):
    files = _serialize_outputs(metrics, manifest, predictions)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        with (directory / name).open("w", encoding="utf-8", newline="") as handle:
            handle.write(content)


def _manifest(rows, summary, metrics, predictions, assessment):
    spec = COHORTS["primary"]
    pipeline = build_pipeline()
    imputer, ridge = pipeline["imputer"], pipeline["ridge"]
    return {
        "experiment_version": EXPERIMENT_VERSION,
        "cohort_name": spec.name,
        "cohort_temporal_standard": spec.temporal_standard,
        "matrix_version": GAME_MODEL_MATRIX_VERSION,
        "elo_context_version": ELO_CONTEXT_VERSION,
        "baseline_model_version": SPREAD_HOME_MARGIN_BASELINE_VERSION,
        "target": SPREAD_TARGET,
        "control_raw_feature_count": len(CONTROL_COLUMNS),
        "treatment_raw_feature_count": len(TREATMENT_COLUMNS),
        "control_feature_columns": list(CONTROL_COLUMNS),
        "elo_context_feature_columns": list(ELO_CONTEXT_COLUMNS),
        "treatment_feature_columns": list(TREATMENT_COLUMNS),
        "ridge_alpha": RIDGE_ALPHA,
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
        "population_summary": summary,
        "cold_start_policy": {
            "cold_starts_excluded": False,
            "cold_start_rating": INITIAL_RATING,
            "cold_start_indicator_added": False,
            "games_prior_predictor": False,
            "season_games_prior_predictor": False,
            "elo_imputation": "None; validated Elo ratings are non-null",
        },
        "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "confidence_level": BOOTSTRAP_CONFIDENCE_LEVEL,
        "bootstrap_method": BOOTSTRAP_METHOD,
        "experiment_data_fingerprint": experiment_fingerprint(rows, spec.seasons),
        "fold_shapes": [
            {field: fold[field] for field in FOLD_SHAPE_FIELDS} for fold in metrics["folds"]
        ],
        "python_version": platform.python_version(),
        "library_versions": {
            name: version(name) for name in ("numpy", "scikit-learn", "scipy", "joblib")
        },
        "promotion_policy": {
            "automatic_promotion": False,
            "eligible_cohort": spec.name,
            "required_conditions": [condition["name"] for condition in assessment["conditions"]],
            "threshold": "All four values strictly > 0; equality fails",
            "interpretation": "Eligibility means later consideration only",
        },
        "promotion_assessment": assessment,
    }


def run_from_rows(matrix_rows, elo_rows, *, output_dir=DEFAULT_OUTPUT_DIR):
    spec = COHORTS["primary"]
    rows, summary = prepare_cohort(matrix_rows, elo_rows, spec)
    metrics, predictions = evaluate_walk_forward(rows, spec.seasons)
    assessment = promotion_assessment(metrics)
    metrics = dict(
        metrics,
        experiment_version=EXPERIMENT_VERSION,
        cohort_name=spec.name,
        cohort_temporal_standard=spec.temporal_standard,
        improvement_convention="positive = CONTROL error metric - TREATMENT error metric",
        promotion_assessment=assessment,
    )
    manifest = _manifest(rows, summary, metrics, predictions, assessment)
    write_outputs(Path(output_dir) / spec.name, metrics, manifest, predictions)
    return {"metrics": metrics, "manifest": manifest}


def run_ablation(engine, *, output_dir=DEFAULT_OUTPUT_DIR):
    seasons = COHORTS["primary"].seasons
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            matrix = load_training_rows(connection, seasons)
            elo = load_elo_context_rows(connection, seasons)
    return run_from_rows(matrix, elo, output_dir=output_dir)
