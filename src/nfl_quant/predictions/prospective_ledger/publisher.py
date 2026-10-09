"""Atomic generic publication batches; model translation belongs to adapters."""

from dataclasses import dataclass

from nfl_quant.predictions.prospective_ledger import repository
from nfl_quant.predictions.prospective_ledger.contract import ProspectivePrediction
from nfl_quant.predictions.prospective_ledger.validation import (
    PredictionValidationError,
    validate_prediction,
)


@dataclass(frozen=True, slots=True)
class BatchResult:
    attempted: int
    inserted: int
    already_published: int
    conflicts: int
    outcomes: tuple[repository.PublicationResult, ...]


class PublicationConflictError(ValueError):
    """The entire batch was rolled back; inserted counts describe attempted writes."""

    def __init__(self, result):
        self.result = result
        super().__init__(f"Immutable publication conflicts: {result.conflicts}; batch rolled back")


def publish_batch(engine, predictions):
    """Validate before opening a transaction; commit only a conflict-free batch."""
    records = tuple(predictions)
    for record in records:
        if not isinstance(record, ProspectivePrediction):
            raise PredictionValidationError("Batch requires ProspectivePrediction records")
        validate_prediction(record)
    with engine.begin() as connection:
        outcomes = tuple(repository.publish(connection, record) for record in records)
        result = BatchResult(
            len(records),
            sum(o.status == repository.PublicationStatus.INSERTED for o in outcomes),
            sum(o.status == repository.PublicationStatus.ALREADY_PUBLISHED for o in outcomes),
            sum(o.status == repository.PublicationStatus.CONFLICT for o in outcomes),
            outcomes,
        )
        if result.conflicts:
            raise PublicationConflictError(result)
    return result
