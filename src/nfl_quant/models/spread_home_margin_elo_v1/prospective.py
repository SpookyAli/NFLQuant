"""Week-start candidate refit from one read-only Matrix/Elo snapshot."""

import csv
import hashlib
import io
import json
import platform
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np
from sqlalchemy import text

from nfl_quant.models.spread_home_margin.dataset import target_array
from nfl_quant.models.spread_home_margin.model import build_pipeline
from nfl_quant.models.spread_home_margin_elo_v1.artifact import predict_home_margins, save_artifact
from nfl_quant.models.spread_home_margin_elo_v1.dataset import (
    LOAD_TRAINING_SQL,
    LOAD_WEEK_SQL,
    data_fingerprint,
    feature_array,
    instant,
    join_elo,
    load_elo_rows,
    load_matrix_rows,
    normalize_target,
    target_week_cutoff,
)
from nfl_quant.models.spread_home_margin_elo_v1.definitions import (
    DEFAULT_ARTIFACT_DIR,
    DEFAULT_OUTPUT_DIR,
    MATRIX_VERSION,
    MODEL_VERSION,
    PREDICTION_COLUMNS,
    feature_contract,
)
from nfl_quant.models.spread_home_margin_elo_v1.publication import GENERATOR


def utc_now():
    return datetime.now(UTC)


@dataclass(frozen=True)
class ProspectiveResult:
    artifact_path: Path
    predictions_path: Path
    manifest_path: Path
    manifest: dict


def run_from_rows(
    training_rows,
    week_rows,
    historical_elo_rows,
    prospective_elo_rows,
    *,
    season,
    week,
    information_cutoff_at,
    output_dir=DEFAULT_OUTPUT_DIR,
    artifact_dir=DEFAULT_ARTIFACT_DIR,
):
    season, week = normalize_target(season, week)
    week_rows, training_rows = list(week_rows), list(training_rows)
    cutoff = target_week_cutoff(week_rows, season, week)
    targets = [r for r in week_rows if r["game_status"] == "scheduled"]
    if not targets:
        raise ValueError("No scheduled target rows")
    if not training_rows:
        raise ValueError("No training rows before cutoff")
    if {r["game_id"] for r in training_rows} & {r["game_id"] for r in targets}:
        raise ValueError("Training and target game IDs overlap")
    for row in training_rows:
        if instant(row.get("kickoff_at")) >= cutoff:
            raise ValueError("Training kickoff must be strictly before cutoff")
    for row in targets:
        if instant(row.get("kickoff_at")) < cutoff:
            raise ValueError("Target kickoff precedes cutoff")
    training = join_elo(training_rows, historical_elo_rows, prospective=False)
    targets = join_elo(targets, prospective_elo_rows, prospective=True)
    information_cutoff_at = instant(information_cutoff_at)
    if any(information_cutoff_at >= instant(r["kickoff_at"]) for r in targets):
        raise ValueError("Information cutoff must be strictly before every target kickoff")
    training_hash = data_fingerprint(training, training=True)
    target_hash = data_fingerprint(targets, training=False)
    pipeline = build_pipeline()
    pipeline.fit(feature_array(training), target_array(training))
    artifact = dict(
        feature_contract(),
        training_rows=len(training),
        training_seasons=sorted({r["season"] for r in training}),
        training_cutoff_at=cutoff.isoformat(),
        training_data_fingerprint=training_hash,
        target_season=season,
        target_week=week,
        target_game_ids=[r["game_id"] for r in targets],
        target_rows=len(targets),
        target_data_fingerprint=target_hash,
        fitted_raw_feature_count=int(pipeline.n_features_in_),
        fitted_transformed_feature_count=int(pipeline.named_steps["ridge"].n_features_in_),
        fitted_pipeline=pipeline,
        python_version=platform.python_version(),
        library_versions={n: version(n) for n in ("numpy", "scikit-learn", "scipy", "joblib")},
    )
    predictions = predict_home_margins(artifact, targets)
    if np.asarray(predictions).shape != (len(targets),) or not np.isfinite(predictions).all():
        raise ValueError("Predictions must be finite and exactly one per target")
    generated = instant(utc_now())
    if generated < information_cutoff_at or any(
        generated > instant(r["kickoff_at"]) for r in targets
    ):
        raise ValueError(
            "Generation must be at or after information cutoff and at or before kickoff"
        )
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=PREDICTION_COLUMNS)
    writer.writeheader()
    for row, predicted in zip(targets, predictions, strict=True):
        writer.writerow(
            {
                **{f: row[f] for f in PREDICTION_COLUMNS[:-1]},
                "kickoff_at": instant(row["kickoff_at"]).isoformat(),
                "predicted_home_margin": predicted,
            }
        )
    prediction_bytes = buffer.getvalue().encode("utf-8")
    artifact.update(
        information_cutoff_at=information_cutoff_at.isoformat(),
        prediction_generated_at=generated.isoformat(),
        generator=GENERATOR,
        predictions_sha256=hashlib.sha256(prediction_bytes).hexdigest(),
    )
    run_name = f"season_{season}_week_{week:02d}"
    artifact_path = Path(artifact_dir) / run_name / f"{MODEL_VERSION}.joblib"
    output = Path(output_dir) / run_name
    manifest = {k: v for k, v in artifact.items() if k != "fitted_pipeline"}
    manifest_text = json.dumps(manifest, indent=2, sort_keys=True, allow_nan=False) + "\n"
    save_artifact(artifact, artifact_path)
    output.mkdir(parents=True, exist_ok=True)
    predictions_path, manifest_path = output / "predictions.csv", output / "manifest.json"
    predictions_path.write_bytes(prediction_bytes)
    manifest_path.write_text(manifest_text, encoding="utf-8")
    return ProspectiveResult(artifact_path, predictions_path, manifest_path, manifest)


def run_spread_home_margin_elo_v1_prospective(
    engine, season, week, *, output_dir=DEFAULT_OUTPUT_DIR, artifact_dir=DEFAULT_ARTIFACT_DIR
):
    season, week = normalize_target(season, week)
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            week_rows = load_matrix_rows(
                connection,
                LOAD_WEEK_SQL,
                dict(matrix_version=MATRIX_VERSION, season=season, week=week),
            )
            cutoff = target_week_cutoff(week_rows, season, week)
            targets = [r for r in week_rows if r["game_status"] == "scheduled"]
            if not targets:
                raise ValueError("No scheduled target rows")
            training = load_matrix_rows(
                connection, LOAD_TRAINING_SQL, dict(matrix_version=MATRIX_VERSION, cutoff=cutoff)
            )
            historical = load_elo_rows(
                connection, [r["game_id"] for r in training], prospective=False
            )
            prospective = load_elo_rows(
                connection, [r["game_id"] for r in targets], prospective=True
            )
    information_cutoff_at = utc_now()
    return run_from_rows(
        training,
        week_rows,
        historical,
        prospective,
        season=season,
        week=week,
        information_cutoff_at=information_cutoff_at,
        output_dir=output_dir,
        artifact_dir=artifact_dir,
    )
