"""Generic immutable prospective prediction publication candidates."""

from dataclasses import dataclass
from datetime import datetime

from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.predictions.prospective_ledger.validation import (
    SCHEMA_VERSION,
    utc_datetime,
    validate_prediction,
)


@dataclass(frozen=True, slots=True, kw_only=True)
class ProspectivePrediction:
    """A validated candidate; construction does not publish or persist it.

    Publication identity is game/model/cutoff only. Changed predictions under
    that identity retain the same key for future repository conflict detection.
    No single model's target semantics are imposed here.
    """

    game_id: int
    model_name: str
    model_version: str
    feature_set_version: str
    target_name: str
    season: int
    week: int
    kickoff_at: datetime
    information_cutoff_at: datetime
    prediction_generated_at: datetime
    predicted_value: float
    model_artifact_sha256: str
    training_fingerprint: str
    target_fingerprint: str
    generator: str
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self):
        validate_prediction(self)
        for field in ("kickoff_at", "information_cutoff_at", "prediction_generated_at"):
            object.__setattr__(self, field, utc_datetime(getattr(self, field), field))
        for field in ("game_id", "season", "week"):
            object.__setattr__(self, field, int(getattr(self, field)))
        object.__setattr__(self, "predicted_value", float(self.predicted_value))

    @property
    def publication_key(self) -> str:
        """SHA-256 of sorted compact UTF-8 JSON containing exactly the four key fields.

        Cutoff uses UTC ISO 8601 with explicit +00:00 and six microsecond digits.
        Predictions, provenance, schema, and generation time are not identity.
        Strings retain their exact validated spelling, including Unicode.
        """
        return build_source_record_hash(
            {
                "game_id": self.game_id,
                "model_name": self.model_name,
                "model_version": self.model_version,
                "information_cutoff_at": self.information_cutoff_at.isoformat(
                    timespec="microseconds"
                ),
            }
        )
