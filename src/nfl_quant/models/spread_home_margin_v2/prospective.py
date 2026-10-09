"""Strict kickoff-cutoff refits for scheduled Matrix V1 slates, independent of evaluation."""

import csv
import hashlib
import json
import platform
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from numbers import Integral
from pathlib import Path

import numpy as np
from sqlalchemy import text

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MATRIX_STORAGE_NAMES,
    MODEL_FEATURE_COLUMNS,
)
from nfl_quant.models.spread_home_margin.dataset import (
    DATA_FIELDS,
    feature_array,
    target_array,
    training_data_fingerprint,
)
from nfl_quant.models.spread_home_margin.definitions import RIDGE_ALPHA, SPREAD_TARGET
from nfl_quant.models.spread_home_margin_v2.artifact import predict_home_margins, save_artifact
from nfl_quant.models.spread_home_margin_v2.definitions import (
    MATCHUP_FEATURE_VERSION,
    MATCHUP_INTERACTION_COLUMNS,
    SPREAD_HOME_MARGIN_V2_VERSION,
)
from nfl_quant.models.spread_home_margin_v2.model import build_pipeline

DEFAULT_ARTIFACT_DIR = Path("artifacts/spread_home_margin_v2/prospective")
DEFAULT_OUTPUT_DIR = Path("outputs/models/spread_home_margin_v2/prospective")
PREDICTION_COLUMNS = (
    "game_id",
    "season",
    "week",
    "kickoff_at",
    "home_team_id",
    "away_team_id",
    "predicted_home_margin",
)
SELECT = (
    "SELECT "
    + ", ".join(f"m.{MATRIX_STORAGE_NAMES.get(f, f)} AS c{i}" for i, f in enumerate(DATA_FIELDS))
    + " FROM models.game_feature_matrix AS m "
)
LOAD_WEEK_SQL = text(
    SELECT + "WHERE m.matrix_version = :matrix_version "
    "AND m.season = :season AND m.week = :week ORDER BY m.kickoff_at, m.game_id"
)
LOAD_TRAINING_SQL = text(
    SELECT + "WHERE m.matrix_version = :matrix_version "
    "AND m.game_status = 'final' AND m.target_home_margin IS NOT NULL "
    "AND m.kickoff_at < :cutoff ORDER BY m.kickoff_at, m.game_id"
)


@dataclass(frozen=True)
class ProspectiveResult:
    artifact_path: Path
    predictions_path: Path
    manifest_path: Path
    manifest: dict


def normalize_target(season, week):
    for name, value, minimum in (("season", season, 2018), ("week", week, 0)):
        if isinstance(value, bool) or not isinstance(value, Integral) or value < minimum:
            raise ValueError(f"{name} must be an integer >= {minimum}")
    return int(season), int(week)


def _kickoff(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("kickoff_at must be present and timezone-aware")
    return value.astimezone(UTC)


def _identities(rows):
    seen = set()
    for row in rows:
        for field in ("game_id", "home_team_id", "away_team_id"):
            value = row.get(field)
            if isinstance(value, bool) or not isinstance(value, Integral) or value <= 0:
                raise ValueError(f"Invalid {field}")
        if row["game_id"] in seen:
            raise ValueError(f"Duplicate game_id: {row['game_id']}")
        seen.add(row["game_id"])
        if row.get("matrix_version") != GAME_MODEL_MATRIX_VERSION:
            raise ValueError("Wrong matrix version; expected game_matrix_v1")
        _kickoff(row.get("kickoff_at"))
    return seen


def target_week_cutoff(rows, season, week):
    if not rows:
        raise ValueError("No target-week matrix rows")
    _identities(rows)
    for row in rows:
        normalize_target(row.get("season"), week)
        normalize_target(season, row.get("week"))
        if row.get("season") != season or row.get("week") != week:
            raise ValueError("Wrong target season/week")
        if row.get("game_status") not in ("final", "scheduled"):
            raise ValueError("Unsupported target-week status; expected final or scheduled")
    return min(_kickoff(row["kickoff_at"]) for row in rows)


def _load(connection, statement, params):
    return [
        {field: r[f"c{i}"] for i, field in enumerate(DATA_FIELDS)}
        for r in connection.execute(statement, params).mappings()
    ]


def target_data_fingerprint(rows):
    """Hash canonical scoring identities and upstream semantic matrix hashes."""
    ordered = sorted(rows, key=lambda row: (row["kickoff_at"], row["game_id"]))
    representation = [[int(row["game_id"]), row["source_fingerprint"]] for row in ordered]
    return hashlib.sha256(
        json.dumps(
            representation, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        ).encode("utf-8")
    ).hexdigest()


def run_from_rows(
    training_rows,
    target_rows,
    *,
    season,
    week,
    cutoff,
    output_dir=DEFAULT_OUTPUT_DIR,
    artifact_dir=DEFAULT_ARTIFACT_DIR,
):
    """Validate every supplied row before fitting; never filter invalid training inputs."""
    season, week = normalize_target(season, week)
    cutoff = _kickoff(cutoff)
    training, targets = list(training_rows), list(target_rows)
    if not training:
        raise ValueError("No eligible training rows before cutoff")
    if not targets:
        raise ValueError("No scheduled target rows")
    train_ids, target_ids = _identities(training), _identities(targets)
    if train_ids & target_ids:
        raise ValueError("Training and target game IDs overlap")
    for row in training:
        if row.get("game_status") != "final" or row.get(SPREAD_TARGET) is None:
            raise ValueError("Training rows must be final and labeled")
        if _kickoff(row["kickoff_at"]) >= cutoff:
            raise ValueError("Training kickoff must be strictly before cutoff")
        normalize_target(row.get("season"), 0)
    for row in targets:
        normalize_target(row.get("season"), row.get("week"))
        if row.get("game_status") != "scheduled":
            raise ValueError("Target rows must be scheduled")
        if row.get("season") != season or row.get("week") != week:
            raise ValueError("Wrong target season/week")
        if _kickoff(row["kickoff_at"]) < cutoff:
            raise ValueError("Target kickoff precedes cutoff")
    training.sort(key=lambda r: (r["kickoff_at"], r["game_id"]))
    targets.sort(key=lambda r: (r["kickoff_at"], r["game_id"]))
    x, y = feature_array(training), target_array(training)
    feature_array(targets)
    fingerprint = training_data_fingerprint(training)
    target_fingerprint = target_data_fingerprint(targets)
    pipeline = build_pipeline()
    pipeline.fit(x, y)
    artifact = {
        "model_version": SPREAD_HOME_MARGIN_V2_VERSION,
        "matchup_feature_version": MATCHUP_FEATURE_VERSION,
        "matrix_version": GAME_MODEL_MATRIX_VERSION,
        "target_name": SPREAD_TARGET,
        "raw_feature_columns": tuple(MODEL_FEATURE_COLUMNS),
        "matchup_interaction_columns": MATCHUP_INTERACTION_COLUMNS,
        "raw_feature_count": len(MODEL_FEATURE_COLUMNS),
        "matchup_feature_count": len(MATCHUP_INTERACTION_COLUMNS),
        "core_feature_count": len(MODEL_FEATURE_COLUMNS) + len(MATCHUP_INTERACTION_COLUMNS),
        "ridge_alpha": RIDGE_ALPHA,
        "fitted_transformed_feature_count": int(pipeline.named_steps["ridge"].n_features_in_),
        "training_rows": len(training),
        "training_seasons": sorted({int(r["season"]) for r in training}),
        "training_data_fingerprint": fingerprint,
        "training_cutoff_at": cutoff.isoformat(),
        "target_season": season,
        "target_week": week,
        "target_game_ids": [int(r["game_id"]) for r in targets],
        "target_rows": len(targets),
        "target_data_fingerprint": target_fingerprint,
        "fitted_pipeline": pipeline,
        "python_version": platform.python_version(),
        "library_versions": {n: version(n) for n in ("numpy", "scikit-learn", "scipy", "joblib")},
    }
    predictions = predict_home_margins(artifact, targets)
    artifact["prediction_generated_at"] = datetime.now(UTC).isoformat()
    artifact["generator"] = "spread_home_margin_v2_prospective"
    if len(predictions) != len(targets) or not np.isfinite(predictions).all():
        raise ValueError("Predictions must be finite and exactly one per target game")
    run_name = f"season_{season}_week_{week:02d}"
    artifact_path = Path(artifact_dir) / run_name / f"{SPREAD_HOME_MARGIN_V2_VERSION}.joblib"
    output = Path(output_dir) / run_name
    manifest = {k: val for k, val in artifact.items() if k != "fitted_pipeline"}
    save_artifact(artifact, artifact_path)
    output.mkdir(parents=True, exist_ok=True)
    predictions_path, manifest_path = output / "predictions.csv", output / "manifest.json"
    with predictions_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=PREDICTION_COLUMNS)
        writer.writeheader()
        for row, prediction in zip(targets, predictions, strict=True):
            writer.writerow(
                {
                    **{f: row[f] for f in PREDICTION_COLUMNS[:-1]},
                    "kickoff_at": _kickoff(row["kickoff_at"]).isoformat(),
                    "predicted_home_margin": prediction,
                }
            )
    manifest["predictions_sha256"] = hashlib.sha256(predictions_path.read_bytes()).hexdigest()
    manifest_text = json.dumps(manifest, indent=2, sort_keys=True, allow_nan=False) + "\n"
    manifest_path.write_text(manifest_text, encoding="utf-8")
    return ProspectiveResult(artifact_path, predictions_path, manifest_path, manifest)


def run_spread_home_margin_v2_prospective(
    engine, season, week, *, output_dir=DEFAULT_OUTPUT_DIR, artifact_dir=DEFAULT_ARTIFACT_DIR
):
    """Load one read-only snapshot, close it, then fit and score locally."""
    season, week = normalize_target(season, week)
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            week_rows = _load(
                connection,
                LOAD_WEEK_SQL,
                dict(matrix_version=GAME_MODEL_MATRIX_VERSION, season=season, week=week),
            )
            cutoff = target_week_cutoff(week_rows, season, week)
            targets = [r for r in week_rows if r["game_status"] == "scheduled"]
            if not targets:
                raise ValueError("No scheduled target rows")
            training = _load(
                connection,
                LOAD_TRAINING_SQL,
                dict(matrix_version=GAME_MODEL_MATRIX_VERSION, cutoff=cutoff),
            )
    return run_from_rows(
        training,
        targets,
        season=season,
        week=week,
        cutoff=cutoff,
        output_dir=output_dir,
        artifact_dir=artifact_dir,
    )
