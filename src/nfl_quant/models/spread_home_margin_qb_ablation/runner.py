"""Read-only data snapshot and local experiment reports; no final refit/artifact."""

import csv
import json
import platform
from datetime import UTC
from importlib.metadata import version
from pathlib import Path

from sqlalchemy import text

from nfl_quant.features.team_game_qb_context.definitions import QB_CONTEXT_VERSION
from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.game_feature_matrix.repository import load_stored_matrix as load_v1
from nfl_quant.models.game_feature_matrix_v2.definitions import (
    GAME_MODEL_MATRIX_V2_VERSION,
    MODEL_FEATURE_COLUMNS_V2,
)
from nfl_quant.models.game_feature_matrix_v2.repository import load_stored_matrix as load_v2
from nfl_quant.models.spread_home_margin.dataset import training_data_fingerprint
from nfl_quant.models.spread_home_margin.definitions import RIDGE_ALPHA, normalize_training_seasons
from nfl_quant.models.spread_home_margin_qb_ablation.dataset import prepare_paired_rows
from nfl_quant.models.spread_home_margin_qb_ablation.definitions import (
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
    DEFAULT_OUTPUT_DIR,
    EXPERIMENT_VERSION,
    PREDICTION_COLUMNS,
)
from nfl_quant.models.spread_home_margin_qb_ablation.evaluation import evaluate_walk_forward


def run_from_rows(rows, reference_rows, seasons, *, output_dir=DEFAULT_OUTPUT_DIR):
    seasons = normalize_training_seasons(seasons)
    rows = prepare_paired_rows(rows, reference_rows, seasons)
    metrics, predictions = evaluate_walk_forward(rows, reference_rows, seasons)
    manifest = {
        "experiment_version": EXPERIMENT_VERSION,
        "matrix_version": GAME_MODEL_MATRIX_V2_VERSION,
        "qb_context_version": QB_CONTEXT_VERSION,
        "control_feature_count": len(MODEL_FEATURE_COLUMNS),
        "treatment_raw_feature_count": len(MODEL_FEATURE_COLUMNS_V2),
        "ridge_alpha": RIDGE_ALPHA,
        "control_feature_columns": MODEL_FEATURE_COLUMNS,
        "treatment_feature_columns": MODEL_FEATURE_COLUMNS_V2,
        "seasons": list(seasons),
        "oof_test_seasons": list(seasons[1:]),
        "training_rows": len(rows),
        "oof_games": len(predictions),
        "folds": [
            {
                k: v
                for k, v in f.items()
                if k
                in (
                    "training_seasons",
                    "test_season",
                    "n_train",
                    "n_test",
                    "control_transformed_feature_count",
                    "treatment_transformed_feature_count",
                )
            }
            for f in metrics["folds"]
        ],
        "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "training_data_fingerprint": training_data_fingerprint(rows),
        "python_version": platform.python_version(),
        "library_versions": {n: version(n) for n in ("numpy", "scikit-learn", "scipy", "joblib")},
    }
    metrics.update(
        experiment_version=EXPERIMENT_VERSION, matrix_version=GAME_MODEL_MATRIX_V2_VERSION
    )
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    for name, data in (("metrics", metrics), ("manifest", manifest)):
        (directory / f"{name}.json").write_text(
            json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
        )
    with (directory / "walk_forward_predictions.csv").open(
        "w", newline="", encoding="utf-8"
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=PREDICTION_COLUMNS)
        writer.writeheader()
        for row in predictions:
            writer.writerow({**row, "kickoff_at": row["kickoff_at"].astimezone(UTC).isoformat()})
    return metrics, manifest


def run_ablation(engine, seasons, *, output_dir=DEFAULT_OUTPUT_DIR):
    seasons = normalize_training_seasons(seasons)
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            rows, reference = [], []
            for season in seasons:
                rows.extend(load_v2(connection, season=season))
                reference.extend(load_v1(connection, season=season))
    return run_from_rows(rows, reference, seasons, output_dir=output_dir)
