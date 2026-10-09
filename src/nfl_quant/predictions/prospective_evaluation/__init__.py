"""Pure evaluation of supplied frozen publications; no prediction regeneration or DB access."""

from nfl_quant.predictions.prospective_evaluation.domain import (
    EvaluationMetrics,
    EvaluationValidationError,
    PredictionEvaluation,
    actual_home_margin,
    aggregate_evaluations,
    evaluate_prediction,
)

__all__ = [
    "EvaluationMetrics",
    "EvaluationValidationError",
    "PredictionEvaluation",
    "actual_home_margin",
    "aggregate_evaluations",
    "evaluate_prediction",
]
