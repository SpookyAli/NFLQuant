"""Evaluate supplied frozen publications only; never reconstruct clocks, features, or models.

Actual values are supplied final realized targets. Their retrieval and final-game
verification belong to a later adapter; this module cannot establish those facts.
"""

from dataclasses import dataclass, field
from math import fsum, isfinite, sqrt
from numbers import Real
from re import fullmatch

from nfl_quant.predictions.prospective_ledger.repository import StoredPublication
from nfl_quant.predictions.prospective_ledger.validation import utc_datetime, validate_prediction


class EvaluationValidationError(ValueError):
    """Invalid evaluation inputs or unrepresentable finite metrics."""


def _finite(value, name):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise EvaluationValidationError(f"{name} must be finite numeric")
    try:
        value = float(value)
    except (ValueError, OverflowError) as exc:
        raise EvaluationValidationError(f"{name} must be finite numeric") from exc
    if not isfinite(value):
        raise EvaluationValidationError(f"{name} must be finite numeric")
    return value


@dataclass(frozen=True, slots=True, kw_only=True)
class PredictionEvaluation:
    """Audit identity and unrounded errors; positive error means overprediction."""

    publication_key: str
    game_id: int
    model_name: str
    model_version: str
    target_name: str
    predicted_value: float
    actual_value: float
    prediction_error: float = field(init=False)
    absolute_error: float = field(init=False)
    squared_error: float = field(init=False)

    def __post_init__(self):
        if (
            not isinstance(self.publication_key, str)
            or fullmatch(r"[0-9a-f]{64}", self.publication_key) is None
        ):
            raise EvaluationValidationError("Invalid stored publication_key")
        if isinstance(self.game_id, bool) or not isinstance(self.game_id, int) or self.game_id <= 0:
            raise EvaluationValidationError("game_id must be a positive integer")
        for name in ("model_name", "model_version", "target_name"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise EvaluationValidationError(f"{name} must be nonblank")
        predicted = _finite(self.predicted_value, "predicted_value")
        actual = _finite(self.actual_value, "actual_value")
        error = _finite(predicted - actual, "prediction_error")
        squared = _finite(error * error, "squared_error")
        for name, value in (
            ("predicted_value", predicted),
            ("actual_value", actual),
            ("prediction_error", error),
            ("absolute_error", abs(error)),
            ("squared_error", squared),
        ):
            object.__setattr__(self, name, value)


@dataclass(frozen=True, slots=True)
class EvaluationMetrics:
    count: int
    mae: float
    rmse: float
    bias: float


def evaluate_prediction(publication, *, actual_value, target_name):
    """Preserve stored identity and require explicit realized-target compatibility.

    Consuming StoredPublication establishes the input boundary, not proof that a
    caller constructed it from persistent storage. No repository function is called.
    """
    if not isinstance(publication, StoredPublication):
        raise EvaluationValidationError("Evaluation requires a StoredPublication")
    validate_prediction(publication.prediction)
    utc_datetime(publication.published_at, "published_at")
    prediction = publication.prediction
    if target_name != prediction.target_name:
        raise EvaluationValidationError("Realized target_name does not match prediction")
    return PredictionEvaluation(
        publication_key=publication.publication_key,
        game_id=prediction.game_id,
        model_name=prediction.model_name,
        model_version=prediction.model_version,
        target_name=prediction.target_name,
        predicted_value=prediction.predicted_value,
        actual_value=actual_value,
    )


def aggregate_evaluations(evaluations):
    """Pool individual errors with no rounding; do not mix incompatible targets."""
    rows = tuple(evaluations)
    if not rows:
        raise EvaluationValidationError("Evaluation batch must be nonempty")
    if any(not isinstance(row, PredictionEvaluation) for row in rows):
        raise EvaluationValidationError("Batch requires PredictionEvaluation records")
    if len({row.target_name for row in rows}) != 1:
        raise EvaluationValidationError("Cannot aggregate incompatible targets")
    count = len(rows)
    # Divide before summing to avoid overflowing a representable finite mean.
    return EvaluationMetrics(
        count=count,
        mae=fsum(row.absolute_error / count for row in rows),
        rmse=sqrt(fsum(row.squared_error / count for row in rows)),
        bias=fsum(row.prediction_error / count for row in rows),
    )


def actual_home_margin(home_score, away_score):
    """Pure final-score adapter matching Matrix V1's integer score contract.

    Canonical target_home_margin = home_score - away_score; ties remain valid.
    The existing builder embeds this arithmetic; it exposes no reusable helper.
    """
    for name, value in (("home_score", home_score), ("away_score", away_score)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise EvaluationValidationError(f"{name} must be a nonnegative integer")
    return _finite(home_score - away_score, "actual_home_margin")
