"""Read-only operational evaluation; no model execution or persisted outputs."""

from dataclasses import asdict, dataclass

from sqlalchemy import text

from nfl_quant.models.spread_home_margin.definitions import SPREAD_TARGET
from nfl_quant.predictions.prospective_evaluation import source
from nfl_quant.predictions.prospective_evaluation.domain import (
    EvaluationMetrics,
    EvaluationValidationError,
    PredictionEvaluation,
    aggregate_evaluations,
    evaluate_prediction,
)


@dataclass(frozen=True, slots=True)
class EvaluationScope:
    model_name: str
    model_version: str
    season: int
    week: int
    target_name: str

    def __post_init__(self):
        for name in ("model_name", "model_version", "target_name"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise EvaluationValidationError(f"{name} must be nonblank")
        for name in ("season", "week"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise EvaluationValidationError(f"{name} must be a positive integer")
        if self.target_name != SPREAD_TARGET:
            raise EvaluationValidationError(f"Unsupported requested target: {self.target_name}")


@dataclass(frozen=True, slots=True)
class EvaluationBatch:
    scope: EvaluationScope
    total_publications: int
    evaluable_count: int
    not_final_yet_count: int
    not_prospectively_published_count: int
    unsupported_target_count: int
    invalid_final_result_count: int
    metrics: EvaluationMetrics | None
    evaluations: tuple[PredictionEvaluation, ...]


def run_evaluation(engine, scope: EvaluationScope) -> EvaluationBatch:
    """One consistent snapshot, followed by pure publication-level CP1 metrics."""
    if not isinstance(scope, EvaluationScope):
        raise EvaluationValidationError("Evaluation requires EvaluationScope")
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            candidates = source.load_candidates(connection, **asdict(scope))
    candidates = sorted(
        candidates,
        key=lambda c: (
            c.publication.prediction.season,
            c.publication.prediction.week,
            c.publication.prediction.game_id,
            c.publication.prediction.information_cutoff_at,
            c.publication.publication_key,
        ),
    )
    counts = {status: 0 for status in source.EligibilityStatus}
    evaluations = []
    for candidate in candidates:
        if not isinstance(candidate.status, source.EligibilityStatus):
            raise EvaluationValidationError("Unknown candidate eligibility status")
        counts[candidate.status] += 1
        if candidate.status == source.EligibilityStatus.EVALUABLE:
            evaluations.append(
                evaluate_prediction(
                    candidate.publication,
                    actual_value=candidate.actual_value,
                    target_name=candidate.publication.prediction.target_name,
                )
            )
    status = source.EligibilityStatus
    return EvaluationBatch(
        scope,
        len(candidates),
        counts[status.EVALUABLE],
        counts[status.NOT_FINAL_YET],
        counts[status.NOT_PROSPECTIVELY_PUBLISHED],
        counts[status.UNSUPPORTED_TARGET],
        counts[status.INVALID_FINAL_RESULT],
        aggregate_evaluations(evaluations) if evaluations else None,
        tuple(evaluations),
    )
