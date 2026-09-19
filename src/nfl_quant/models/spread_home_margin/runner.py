"""Walk-forward evaluation, separate final refit, and reproducible local outputs."""

import csv
import json
import platform
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC
from importlib.metadata import version
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MODEL_FEATURE_COLUMNS,
)
from nfl_quant.models.spread_home_margin.artifact import save_artifact
from nfl_quant.models.spread_home_margin.dataset import (
    feature_array,
    load_training_rows,
    prepare_training_rows,
    target_array,
    training_data_fingerprint,
)
from nfl_quant.models.spread_home_margin.definitions import (
    DEFAULT_ARTIFACT_DIR,
    DEFAULT_OUTPUT_DIR,
    PREDICTION_COLUMNS,
    RIDGE_ALPHA,
    SPREAD_HOME_MARGIN_BASELINE_VERSION,
    SPREAD_TARGET,
    normalize_training_seasons,
)
from nfl_quant.models.spread_home_margin.evaluation import evaluate_walk_forward
from nfl_quant.models.spread_home_margin.model import build_pipeline


@dataclass(frozen=True, slots=True)
class BaselineRunResult:
    """Paths and reported metrics for one local evaluation/final-refit run."""

    artifact_path: Path
    metrics_path: Path
    predictions_path: Path
    manifest_path: Path
    metrics: dict[str, Any]
    training_rows: int


def run_baseline_from_rows(
    rows: Sequence[Mapping[str, Any]],
    seasons: Sequence[int],
    *,
    output_dir: str | Path = DEFAULT_OUTPUT_DIR,
    artifact_dir: str | Path = DEFAULT_ARTIFACT_DIR,
) -> BaselineRunResult:
    """Evaluate first, then independently refit all requested labeled data and save outputs."""

    seasons = normalize_training_seasons(seasons)
    rows = prepare_training_rows(rows, seasons)
    evaluation = evaluate_walk_forward(rows, seasons)
    pipeline = build_pipeline()
    pipeline.fit(feature_array(rows), target_array(rows))
    artifact = {
        "model_version": SPREAD_HOME_MARGIN_BASELINE_VERSION,
        "matrix_version": GAME_MODEL_MATRIX_VERSION,
        "target_name": SPREAD_TARGET,
        "feature_columns": tuple(MODEL_FEATURE_COLUMNS),
        "ridge_alpha": RIDGE_ALPHA,
        "training_seasons": list(seasons),
        "training_rows": len(rows),
        "training_data_fingerprint": training_data_fingerprint(rows),
        "fitted_pipeline": pipeline,
        "library_versions": {
            name: version(name) for name in ("numpy", "scikit-learn", "scipy", "joblib")
        },
        "python_version": platform.python_version(),
    }
    artifact_path = Path(artifact_dir) / f"{SPREAD_HOME_MARGIN_BASELINE_VERSION}.joblib"
    output_dir = Path(output_dir)
    metrics = {
        "model_version": SPREAD_HOME_MARGIN_BASELINE_VERSION,
        "matrix_version": GAME_MODEL_MATRIX_VERSION,
        "target": SPREAD_TARGET,
        "ridge_alpha": RIDGE_ALPHA,
        "feature_count": len(MODEL_FEATURE_COLUMNS),
        "requested_seasons": list(seasons),
        "folds": list(evaluation.folds),
        "aggregate_oof": evaluation.aggregate_oof,
    }
    manifest = {
        key: value
        for key, value in artifact.items()
        if key not in ("fitted_pipeline", "target_name")
    }
    manifest.update(target=SPREAD_TARGET, artifact_path=str(artifact_path.resolve()))
    output_dir.mkdir(parents=True, exist_ok=True)
    save_artifact(artifact, artifact_path)
    metrics_path, manifest_path = output_dir / "metrics.json", output_dir / "manifest.json"
    for path, value in ((metrics_path, metrics), (manifest_path, manifest)):
        path.write_text(
            json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
        )
    predictions_path = output_dir / "walk_forward_predictions.csv"
    with predictions_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=PREDICTION_COLUMNS)
        writer.writeheader()
        for row in evaluation.predictions:
            writer.writerow({**row, "kickoff_at": row["kickoff_at"].astimezone(UTC).isoformat()})
    return BaselineRunResult(
        artifact_path, metrics_path, predictions_path, manifest_path, metrics, len(rows)
    )


def run_spread_home_margin_baseline(
    engine: Engine,
    seasons: Sequence[int],
    *,
    output_dir: str | Path = DEFAULT_OUTPUT_DIR,
    artifact_dir: str | Path = DEFAULT_ARTIFACT_DIR,
) -> BaselineRunResult:
    """Read the matrix in a read-only snapshot, then train/export after closing the connection."""

    seasons = normalize_training_seasons(seasons)
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            rows = load_training_rows(connection, seasons)
    return run_baseline_from_rows(rows, seasons, output_dir=output_dir, artifact_dir=artifact_dir)
