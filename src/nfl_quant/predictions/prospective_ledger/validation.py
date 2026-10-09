"""Validation for immutable prospective publication candidates; no persistence."""

from datetime import UTC, datetime
from math import isfinite
from numbers import Integral, Real
from re import fullmatch
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from nfl_quant.predictions.prospective_ledger.contract import ProspectivePrediction

SCHEMA_VERSION = "prospective_prediction_ledger_v1"


class PredictionValidationError(ValueError):
    """A candidate violates the prospective prediction domain contract."""


def utc_datetime(value: datetime, field: str) -> datetime:
    """Require an aware datetime and preserve its instant in UTC."""
    try:
        if not isinstance(value, datetime) or value.utcoffset() is None:
            raise PredictionValidationError(f"{field} must be a timezone-aware datetime")
        return value.astimezone(UTC)
    except (TypeError, ValueError, OverflowError) as exc:
        raise PredictionValidationError(f"{field} must be a valid timezone-aware datetime") from exc


def validate_prediction(record: ProspectivePrediction) -> None:
    """Validate metadata, positive identities, finite prediction, and pre-kickoff clocks.

    This validates the candidate's declared metadata, not the truth of upstream
    point-in-time provenance. Source verification belongs to later integration.
    """
    for field in ("game_id", "season", "week"):
        value = getattr(record, field)
        if isinstance(value, bool) or not isinstance(value, Integral) or value <= 0:
            raise PredictionValidationError(f"{field} must be a positive integer")
    for field in (
        "model_name",
        "model_version",
        "feature_set_version",
        "target_name",
        "generator",
        "schema_version",
        "training_fingerprint",
        "target_fingerprint",
    ):
        value = getattr(record, field)
        if not isinstance(value, str) or not value.strip():
            raise PredictionValidationError(f"{field} must be a nonblank string")
    if record.schema_version != SCHEMA_VERSION:
        raise PredictionValidationError(f"schema_version must be {SCHEMA_VERSION}")
    digest = record.model_artifact_sha256
    if not isinstance(digest, str) or fullmatch(r"[0-9a-fA-F]{64}", digest) is None:
        raise PredictionValidationError("model_artifact_sha256 must be a 64-character hex digest")
    value = record.predicted_value
    if isinstance(value, bool) or not isinstance(value, Real):
        raise PredictionValidationError("predicted_value must be finite numeric")
    try:
        if not isfinite(float(value)):
            raise PredictionValidationError("predicted_value must be finite numeric")
    except (TypeError, ValueError, OverflowError) as exc:
        raise PredictionValidationError("predicted_value must be finite numeric") from exc
    kickoff = utc_datetime(record.kickoff_at, "kickoff_at")
    cutoff = utc_datetime(record.information_cutoff_at, "information_cutoff_at")
    generated = utc_datetime(record.prediction_generated_at, "prediction_generated_at")
    if cutoff >= kickoff:
        raise PredictionValidationError("information_cutoff_at must be strictly before kickoff_at")
    if generated < cutoff:
        raise PredictionValidationError(
            "prediction_generated_at must be at or after information_cutoff_at"
        )
    if generated > kickoff:
        raise PredictionValidationError("prediction_generated_at must be at or before kickoff_at")
