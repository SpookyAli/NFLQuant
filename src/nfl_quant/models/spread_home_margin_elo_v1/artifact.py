"""Dedicated trusted-joblib artifact validation for the 122-feature Elo candidate."""

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
from sklearn.pipeline import Pipeline
from sklearn.utils.validation import check_is_fitted

from nfl_quant.models.spread_home_margin.model import build_pipeline
from nfl_quant.models.spread_home_margin_elo_v1.dataset import feature_array, instant, integer
from nfl_quant.models.spread_home_margin_elo_v1.definitions import feature_contract


def validate_artifact(artifact):
    if not isinstance(artifact, Mapping):
        raise ValueError("Artifact must be a mapping")
    for field, value in feature_contract().items():
        if artifact.get(field) != value:
            raise ValueError(f"Incompatible artifact {field}")
    required = (
        "training_rows",
        "training_seasons",
        "training_cutoff_at",
        "training_data_fingerprint",
        "target_season",
        "target_week",
        "target_game_ids",
        "target_rows",
        "target_data_fingerprint",
        "python_version",
        "library_versions",
        "fitted_raw_feature_count",
        "fitted_transformed_feature_count",
        "fitted_pipeline",
    )
    if any(k not in artifact for k in required):
        raise ValueError("Missing artifact metadata")
    integer(artifact["fitted_raw_feature_count"], "fitted_raw_feature_count", 1)
    integer(artifact["fitted_transformed_feature_count"], "fitted_transformed_feature_count", 1)
    integer(artifact["training_rows"], "training_rows", 1)
    integer(artifact["target_rows"], "target_rows", 1)
    integer(artifact["target_season"], "target_season", 2018)
    integer(artifact["target_week"], "target_week")
    seasons = artifact["training_seasons"]
    if not isinstance(seasons, (tuple, list)) or not seasons:
        raise ValueError("Invalid training seasons")
    normalized = [integer(s, "training season", 2018) for s in seasons]
    if normalized != sorted(set(normalized)):
        raise ValueError("Training seasons must be sorted and unique")
    try:
        instant(datetime.fromisoformat(artifact["training_cutoff_at"]))
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid training_cutoff_at") from exc
    ids = artifact["target_game_ids"]
    if not isinstance(ids, (list, tuple)):
        raise ValueError("Invalid target_game_ids")
    ids = [integer(i, "target game ID", 1) for i in ids]
    if len(set(ids)) != len(ids) or len(ids) != artifact["target_rows"]:
        raise ValueError("Invalid target ID population")
    for name in ("training_data_fingerprint", "target_data_fingerprint"):
        value = artifact[name]
        if (
            not isinstance(value, str)
            or len(value) != 64
            or any(c not in "0123456789abcdef" for c in value)
        ):
            raise ValueError(f"Invalid {name}")
    if not isinstance(artifact["python_version"], str) or not artifact["python_version"]:
        raise ValueError("Missing Python version")
    libraries = artifact["library_versions"]
    if not isinstance(libraries, Mapping) or any(
        not isinstance(libraries.get(k), str) or not libraries[k]
        for k in ("numpy", "scikit-learn", "scipy", "joblib")
    ):
        raise ValueError("Missing library versions")
    pipeline, template = artifact["fitted_pipeline"], build_pipeline()
    if not isinstance(pipeline, Pipeline) or list(pipeline.named_steps) != list(
        template.named_steps
    ):
        raise ValueError("Incompatible pipeline stage order")
    for name, step in pipeline.steps:
        reference = template.named_steps[name]
        if type(step) is not type(reference) or joblib.hash(
            step.get_params(deep=False)
        ) != joblib.hash(reference.get_params(deep=False)):
            raise ValueError(f"Incompatible pipeline configuration: {name}")
        try:
            check_is_fitted(step)
        except (ValueError, AttributeError) as exc:
            raise ValueError(f"Unfitted pipeline stage: {name}") from exc
    try:
        imputer, scaler, ridge = (pipeline.named_steps[n] for n in ("imputer", "scaler", "ridge"))
        width = 122 + len(imputer.indicator_.features_)
        if (
            pipeline.n_features_in_ != 122
            or artifact["fitted_raw_feature_count"] != 122
            or scaler.n_features_in_ != width
            or ridge.n_features_in_ != width
            or artifact["fitted_transformed_feature_count"] != width
        ):
            raise ValueError("Incompatible fitted dimensions")
    except AttributeError as exc:
        raise ValueError("Incomplete fitted pipeline") from exc


def save_artifact(artifact, path):
    validate_artifact(artifact)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(dict(artifact), path)
    return path


def load_artifact(path):
    """Load trusted joblib input only, then enforce the candidate contract."""
    artifact = joblib.load(path)
    validate_artifact(artifact)
    return artifact


def predict_home_margins(artifact, rows):
    validate_artifact(artifact)
    x = feature_array(rows)
    if not rows:
        return []
    predictions = np.asarray(artifact["fitted_pipeline"].predict(x), dtype=np.float64)
    if predictions.shape != (len(rows),) or not np.isfinite(predictions).all():
        raise ValueError("Predictions must be finite and exactly one per target")
    return predictions.tolist()
