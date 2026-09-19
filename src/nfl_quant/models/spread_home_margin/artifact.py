"""Versioned pipeline artifacts and logical-feature inference without labels."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import joblib
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.utils.validation import check_is_fitted

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MODEL_FEATURE_COLUMNS,
)
from nfl_quant.models.spread_home_margin.dataset import feature_array
from nfl_quant.models.spread_home_margin.definitions import (
    RIDGE_ALPHA,
    SPREAD_HOME_MARGIN_BASELINE_VERSION,
    SPREAD_TARGET,
)


def validate_artifact(artifact: Mapping[str, Any]) -> None:
    """Reject incompatible versions, predictor order, target, or fitted pipeline configuration."""

    if not isinstance(artifact, Mapping):
        raise ValueError("Artifact must be a structured mapping.")
    expected = {
        "model_version": SPREAD_HOME_MARGIN_BASELINE_VERSION,
        "matrix_version": GAME_MODEL_MATRIX_VERSION,
        "target_name": SPREAD_TARGET,
        "ridge_alpha": RIDGE_ALPHA,
    }
    for key, value in expected.items():
        if artifact.get(key) != value:
            raise ValueError(f"Incompatible artifact {key}.")
    if artifact.get("feature_columns") != tuple(MODEL_FEATURE_COLUMNS):
        raise ValueError("Incompatible artifact feature_columns contract or order.")
    pipeline = artifact.get("fitted_pipeline")
    if not isinstance(pipeline, Pipeline) or list(pipeline.named_steps) != [
        "imputer",
        "scaler",
        "ridge",
    ]:
        raise ValueError("Incompatible artifact pipeline.")
    imputer, scaler, ridge = (pipeline.named_steps[name] for name in ("imputer", "scaler", "ridge"))
    if (
        not isinstance(imputer, SimpleImputer)
        or imputer.strategy != "median"
        or imputer.add_indicator is not True
        or imputer.keep_empty_features is not True
        or not isinstance(scaler, StandardScaler)
        or not isinstance(ridge, Ridge)
        or ridge.alpha != RIDGE_ALPHA
        or ridge.solver != "svd"
    ):
        raise ValueError("Incompatible artifact preprocessing or Ridge configuration.")
    try:
        check_is_fitted(ridge)
        if pipeline.n_features_in_ != len(MODEL_FEATURE_COLUMNS):
            raise ValueError("Incompatible fitted predictor count.")
    except AttributeError as exc:
        raise ValueError("Artifact pipeline is not fitted.") from exc


def save_artifact(artifact: Mapping[str, Any], path: str | Path) -> Path:
    """Persist only the structured metadata and fitted sklearn pipeline."""

    validate_artifact(artifact)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(dict(artifact), path)
    return path


def load_artifact(path: str | Path) -> dict[str, Any]:
    """Load a trusted joblib artifact and verify the versioned inference contract."""

    artifact = joblib.load(path)
    validate_artifact(artifact)
    return artifact


def predict_home_margins(
    artifact: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]
) -> list[float]:
    """Predict margins in input order using logical predictors; no target is required."""

    validate_artifact(artifact)
    features = feature_array(rows)
    if not rows:
        return []
    return [float(value) for value in artifact["fitted_pipeline"].predict(features)]
