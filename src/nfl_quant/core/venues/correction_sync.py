"""Venue Correction V1 canonical venue synchronization."""

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.engine import Engine

from nfl_quant.core.venues.correction_reference_v1 import (
    CORRECTION_VENUES,
    validate_correction_reference_contract,
)
from nfl_quant.core.venues.correction_repository import (
    synchronize_correction_venues,
)


@dataclass(frozen=True, slots=True)
class CorrectionVenueSyncResult:
    canonical_venues: int
    venue_rows_changed: int


def sync_correction_venues(
    engine: Engine,
) -> CorrectionVenueSyncResult:
    """Synchronize supplemental Venue Correction V1 records."""

    validate_correction_reference_contract()

    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT pg_advisory_xact_lock("
                "684221706"
                ")"
            )
        )

        (
            venue_ids,
            venue_rows_changed,
        ) = synchronize_correction_venues(
            connection,
            venues=CORRECTION_VENUES,
        )

    return CorrectionVenueSyncResult(
        canonical_venues=len(
            venue_ids
        ),
        venue_rows_changed=venue_rows_changed,
    )