"""Append-only publication and key lookup through caller-owned SQLAlchemy transactions."""

from dataclasses import dataclass, fields
from datetime import datetime
from enum import StrEnum

from sqlalchemy import text
from sqlalchemy.engine import Connection

from nfl_quant.predictions.prospective_ledger.contract import ProspectivePrediction
from nfl_quant.predictions.prospective_ledger.validation import (
    PredictionValidationError,
    utc_datetime,
    validate_prediction,
)

# The complete CP1 payload participates in equality. No database publication metadata does.
_PAYLOAD_FIELDS = tuple(field.name for field in fields(ProspectivePrediction))
_SELECT_SQL = text(
    "SELECT publication_key, " + ", ".join(_PAYLOAD_FIELDS) + ", published_at "
    "FROM predictions.prospective_prediction_ledger WHERE publication_key = :publication_key"
)
_INSERT_SQL = text(
    "INSERT INTO predictions.prospective_prediction_ledger (publication_key, "
    + ", ".join(_PAYLOAD_FIELDS)
    + ") VALUES (:publication_key, "
    + ", ".join(f":{field}" for field in _PAYLOAD_FIELDS)
    + ") "
    "ON CONFLICT (publication_key) DO NOTHING RETURNING publication_key"
)


class PublicationStatus(StrEnum):
    INSERTED = "INSERTED"
    ALREADY_PUBLISHED = "ALREADY_PUBLISHED"
    CONFLICT = "CONFLICT"


class PublicationRepositoryError(ValueError):
    """Stored data or snapshot visibility prevents a reliable publication outcome."""


@dataclass(frozen=True, slots=True)
class PublicationResult:
    status: PublicationStatus
    publication_key: str
    differing_fields: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class StoredPublication:
    publication_key: str
    prediction: ProspectivePrediction
    published_at: datetime


def get_publication(connection: Connection, publication_key: str) -> StoredPublication | None:
    """Retrieve and validate a stored candidate without modifying publication metadata."""
    row = (
        connection.execute(_SELECT_SQL, dict(publication_key=publication_key))
        .mappings()
        .one_or_none()
    )
    if row is None:
        return None
    try:
        prediction = ProspectivePrediction(**{field: row[field] for field in _PAYLOAD_FIELDS})
        published_at = utc_datetime(row["published_at"], "published_at")
        if row["publication_key"] != prediction.publication_key:
            raise PublicationRepositoryError("Stored publication key does not match its identity")
    except (PredictionValidationError, KeyError, TypeError) as exc:
        raise PublicationRepositoryError("Stored publication payload is invalid") from exc
    return StoredPublication(row["publication_key"], prediction, published_at)


def publish(connection: Connection, prediction: ProspectivePrediction) -> PublicationResult:
    """Insert once or compare all immutable fields; never update existing rows.

    Use a caller-owned transaction (normally engine.begin(), READ COMMITTED).
    The unique publication key arbitrates competing inserts. PostgreSQL waits for
    an uncommitted competing writer; a subsequent READ COMMITTED lookup sees its
    committed row. At stronger isolation PostgreSQL may raise a serialization
    failure: retry the entire caller transaction, never infer an outcome from a
    stale snapshot. Unrelated integrity/database exceptions propagate unchanged.
    INSERTED describes this transaction; durability requires the caller's commit.
    """
    if not isinstance(prediction, ProspectivePrediction):
        raise PredictionValidationError("publish requires a ProspectivePrediction")
    validate_prediction(prediction)
    if not connection.in_transaction():
        raise PublicationRepositoryError("publish requires a caller-owned transaction")
    payload = {field: getattr(prediction, field) for field in _PAYLOAD_FIELDS}
    key = prediction.publication_key
    inserted = connection.execute(
        _INSERT_SQL, dict(publication_key=key, **payload)
    ).scalar_one_or_none()
    if inserted is not None:
        return PublicationResult(PublicationStatus.INSERTED, key)
    stored = get_publication(connection, key)
    if stored is None:
        raise PublicationRepositoryError(
            "Conflicting publication is not visible; retry the entire transaction"
        )
    differing = tuple(
        field for field in _PAYLOAD_FIELDS if getattr(stored.prediction, field) != payload[field]
    )
    return PublicationResult(
        PublicationStatus.CONFLICT if differing else PublicationStatus.ALREADY_PUBLISHED,
        key,
        differing,
    )
