"""Validate raw matrix, fixed HGB configuration, and fitted inference contracts."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import joblib
from sklearn.pipeline import Pipeline
from sklearn.utils.validation import check_is_fitted

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MODEL_FEATURE_COLUMNS,
)
from nfl_quant.models.spread_home_margin.dataset import feature_array
from nfl_quant.models.spread_home_margin.definitions import SPREAD_TARGET
from nfl_quant.models.spread_home_margin_nonlinear.definitions import (
    HGB_PARAMETERS,
    SPREAD_HOME_MARGIN_NONLINEAR_VERSION,
)
from nfl_quant.models.spread_home_margin_nonlinear.model import build_pipeline


def validate_artifact(artifact: Mapping[str, Any]) -> None:
    """Reject mismatched versions, columns/order, stage configuration, or fitted dimensions."""

    if not isinstance(artifact, Mapping):
        raise ValueError("Artifact must be a structured mapping.")
    expected = {
        "model_version": SPREAD_HOME_MARGIN_NONLINEAR_VERSION,
        "matrix_version": GAME_MODEL_MATRIX_VERSION,
        "target_name": SPREAD_TARGET,
        "feature_columns": tuple(MODEL_FEATURE_COLUMNS),
        "raw_feature_count": len(MODEL_FEATURE_COLUMNS),
        "hgb_parameters": dict(HGB_PARAMETERS),
    }
    for field, value in expected.items():
        if artifact.get(field) != value:
            raise ValueError(f"Incompatible HGB artifact {field}.")
    pipeline = artifact.get("fitted_pipeline")
    template = build_pipeline()
    if not isinstance(pipeline, Pipeline) or list(pipeline.named_steps) != list(
        template.named_steps
    ):
        raise ValueError("Incompatible HGB pipeline shape/order.")
    for name, step in pipeline.steps:
        reference = template.named_steps[name]
        if type(step) is not type(reference) or joblib.hash(
            step.get_params(deep=False)
        ) != joblib.hash(reference.get_params(deep=False)):
            raise ValueError(f"Incompatible HGB pipeline configuration: {name}.")
        try:
            check_is_fitted(step)
        except (ValueError, AttributeError) as exc:
            raise ValueError(f"HGB pipeline stage {name} is not fitted.") from exc
    imputer, scaler, hgb = (pipeline.named_steps[name] for name in ("imputer", "scaler", "hgb"))
    try:
        scaled_count = len(MODEL_FEATURE_COLUMNS) + len(imputer.indicator_.features_)
        if (
            pipeline.n_features_in_ != len(MODEL_FEATURE_COLUMNS)
            or scaler.n_features_in_ != scaled_count
            or hgb.n_features_in_ != scaled_count
            or artifact.get("fitted_transformed_feature_count") != scaled_count
        ):
            raise ValueError("Incompatible HGB fitted dimensions.")
    except AttributeError as exc:
        raise ValueError("Incomplete HGB fitted pipeline.") from exc


def save_artifact(artifact: Mapping[str, Any], path: str | Path) -> Path:
    """Save a validated HGB pipeline and reproducibility metadata."""

    validate_artifact(artifact)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(dict(artifact), path)
    return path


def load_artifact(path: str | Path) -> dict[str, Any]:
    """Load a trusted joblib file and enforce the HGB inference contract."""

    artifact = joblib.load(path)
    validate_artifact(artifact)
    return artifact


def predict_home_margins(
    artifact: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]
) -> list[float]:
    """Accept the original logical 120-feature rows; no labels/interactions are required."""

    validate_artifact(artifact)
    x = feature_array(rows)
    if not rows:
        return []
    return [float(value) for value in artifact["fitted_pipeline"].predict(x)]
