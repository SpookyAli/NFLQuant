"""Public CP1 domain API for immutable prospective prediction candidates."""

from nfl_quant.predictions.prospective_ledger.contract import ProspectivePrediction
from nfl_quant.predictions.prospective_ledger.validation import (
    SCHEMA_VERSION,
    PredictionValidationError,
    validate_prediction,
)

__all__ = [
    "SCHEMA_VERSION",
    "PredictionValidationError",
    "ProspectivePrediction",
    "validate_prediction",
]
