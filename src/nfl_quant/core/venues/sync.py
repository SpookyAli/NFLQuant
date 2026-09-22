"""Canonical Venue V1 synchronization."""

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.engine import Engine

from nfl_quant.core.venues.reference_v1 import (
    VENUES,
    validate_reference_contract,
)
from nfl_quant.core.venues.repository import (
    get_source_id,
    synchronize_venues,
)


@dataclass(frozen=True, slots=True)
class VenueSyncResult:
    source_id: int
    canonical_venues: int
    venue_rows_changed: int
    external_mappings: int
    mapping_rows_changed: int


def sync_core_venues(
    engine: Engine,
) -> VenueSyncResult:
    """Synchronize Venue Reference V1 into core tables."""

    validate_reference_contract()

    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT pg_advisory_xact_lock("
                "684221703"
                ")"
            )
        )

        source_id = get_source_id(
            connection,
            "nflverse",
        )

        (
            venue_ids,
            venue_rows_changed,
            mapping_rows_changed,
        ) = synchronize_venues(
            connection,
            source_id=source_id,
            venues=VENUES,
        )

    return VenueSyncResult(
        source_id=source_id,
        canonical_venues=len(venue_ids),
        venue_rows_changed=venue_rows_changed,
        external_mappings=len(venue_ids),
        mapping_rows_changed=mapping_rows_changed,
    )