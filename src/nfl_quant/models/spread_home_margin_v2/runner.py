"""Paired evaluation, a new final V2 refit, and local ablation reports."""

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
from nfl_quant.models.spread_home_margin.dataset import (
    feature_array,
    load_training_rows,
    prepare_training_rows,
    target_array,
    training_data_fingerprint,
)
from nfl_quant.models.spread_home_margin.definitions import (
    RIDGE_ALPHA,
    SPREAD_HOME_MARGIN_BASELINE_VERSION,
    SPREAD_TARGET,
    normalize_training_seasons,
)
from nfl_quant.models.spread_home_margin_v2.artifact import save_artifact
from nfl_quant.models.spread_home_margin_v2.definitions import (
    DEFAULT_ARTIFACT_DIR,
    DEFAULT_OUTPUT_DIR,
    MATCHUP_FEATURE_VERSION,
    MATCHUP_INTERACTION_COLUMNS,
    PREDICTION_COLUMNS,
    SPREAD_HOME_MARGIN_V2_VERSION,
)
from nfl_quant.models.spread_home_margin_v2.evaluation import evaluate_walk_forward
from nfl_quant.models.spread_home_margin_v2.model import build_pipeline


@dataclass(frozen=True, slots=True)
class MatchupRunResult:
    """Local artifact/report paths and evaluated metrics."""

    artifact_path: Path
    metrics_path: Path
    predictions_path: Path
    manifest_path: Path
    comparison_path: Path
    metrics: dict[str, Any]
    training_rows: int


def build_comparison_report(metrics: Mapping[str, Any]) -> dict[str, Any]:
    """Report paired absolute improvements neutrally, without significance claims."""

    aggregate = metrics["aggregate_oof"]
    names = ("mae", "rmse", "mean_error", "mean_actual_margin", "mean_predicted_margin")
    return {
        "model_version": SPREAD_HOME_MARGIN_V2_VERSION,
        "v1_model_version": SPREAD_HOME_MARGIN_BASELINE_VERSION,
        "games": aggregate["games"],
        "v2": {name: aggregate[name] for name in names},
        "v1": {name: aggregate[f"v1_{name}"] for name in names},
        "benchmark": {name: aggregate[f"benchmark_{name}"] for name in names},
        "mae_improvement_vs_v1": aggregate["mae_improvement_vs_v1"],
        "rmse_improvement_vs_v1": aggregate["rmse_improvement_vs_v1"],
        "per_season": [
            {
                key: fold[key]
                for key in (
                    "test_season",
                    "n_test",
                    "mae_improvement_vs_v1",
                    "rmse_improvement_vs_v1",
                )
            }
            for fold in metrics["folds"]
        ],
    }


def run_matchup_from_rows(
    rows: Sequence[Mapping[str, Any]],
    seasons: Sequence[int],
    *,
    output_dir: str | Path = DEFAULT_OUTPUT_DIR,
    artifact_dir: str | Path = DEFAULT_ARTIFACT_DIR,
) -> MatchupRunResult:
    """Complete paired OOF evaluation before fitting/saving one fresh final V2 model."""

    seasons = normalize_training_seasons(seasons)
    rows = prepare_training_rows(rows, seasons)
    evaluation = evaluate_walk_forward(rows, seasons)
    pipeline = build_pipeline()
    pipeline.fit(feature_array(rows), target_array(rows))
    counts = {
        "raw_feature_count": len(MODEL_FEATURE_COLUMNS),
        "matchup_feature_count": len(MATCHUP_INTERACTION_COLUMNS),
        "core_feature_count": len(MODEL_FEATURE_COLUMNS) + len(MATCHUP_INTERACTION_COLUMNS),
    }
    artifact = {
        "model_version": SPREAD_HOME_MARGIN_V2_VERSION,
        "matchup_feature_version": MATCHUP_FEATURE_VERSION,
        "matrix_version": GAME_MODEL_MATRIX_VERSION,
        "target_name": SPREAD_TARGET,
        "raw_feature_columns": tuple(MODEL_FEATURE_COLUMNS),
        "matchup_interaction_columns": MATCHUP_INTERACTION_COLUMNS,
        **counts,
        "ridge_alpha": RIDGE_ALPHA,
        "fitted_transformed_feature_count": int(pipeline.named_steps["ridge"].n_features_in_),
        "training_seasons": list(seasons),
        "training_rows": len(rows),
        "training_data_fingerprint": training_data_fingerprint(rows),
        "fitted_pipeline": pipeline,
        "python_version": platform.python_version(),
        "library_versions": {
            name: version(name) for name in ("numpy", "scikit-learn", "scipy", "joblib")
        },
    }
    metrics = {
        "model_version": SPREAD_HOME_MARGIN_V2_VERSION,
        "matchup_feature_version": MATCHUP_FEATURE_VERSION,
        "v1_model_version": SPREAD_HOME_MARGIN_BASELINE_VERSION,
        "matrix_version": GAME_MODEL_MATRIX_VERSION,
        "target": SPREAD_TARGET,
        **counts,
        "ridge_alpha": RIDGE_ALPHA,
        "requested_seasons": list(seasons),
        "folds": list(evaluation.folds),
        "aggregate_oof": evaluation.aggregate_oof,
    }
    artifact_path = Path(artifact_dir) / f"{SPREAD_HOME_MARGIN_V2_VERSION}.joblib"
    manifest = {
        key: value
        for key, value in artifact.items()
        if key not in ("fitted_pipeline", "target_name")
    }
    manifest.update(target=SPREAD_TARGET, artifact_path=str(artifact_path.resolve()))
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    save_artifact(artifact, artifact_path)
    metrics_path = output_dir / "metrics.json"
    manifest_path = output_dir / "manifest.json"
    comparison_path = output_dir / "comparison.json"
    for path, data in (
        (metrics_path, metrics),
        (manifest_path, manifest),
        (comparison_path, build_comparison_report(metrics)),
    ):
        path.write_text(
            json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
        )
    predictions_path = output_dir / "walk_forward_predictions.csv"
    with predictions_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=PREDICTION_COLUMNS)
        writer.writeheader()
        for row in evaluation.predictions:
            writer.writerow({**row, "kickoff_at": row["kickoff_at"].astimezone(UTC).isoformat()})
    return MatchupRunResult(
        artifact_path,
        metrics_path,
        predictions_path,
        manifest_path,
        comparison_path,
        metrics,
        len(rows),
    )


def run_spread_home_margin_v2(
    engine: Engine,
    seasons: Sequence[int],
    *,
    output_dir: str | Path = DEFAULT_OUTPUT_DIR,
    artifact_dir: str | Path = DEFAULT_ARTIFACT_DIR,
) -> MatchupRunResult:
    """Reuse V1's matrix-only loader in a read-only snapshot; train after closing it."""

    seasons = normalize_training_seasons(seasons)
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            rows = load_training_rows(connection, seasons)
    return run_matchup_from_rows(rows, seasons, output_dir=output_dir, artifact_dir=artifact_dir)
