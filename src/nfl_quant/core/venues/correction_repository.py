"""Persistence operations for Venue Correction V1."""

from collections.abc import Sequence

from sqlalchemy.engine import Connection

from nfl_quant.core.venues.correction_reference_v1 import (
    CorrectionVenueReference,
)
from nfl_quant.core.venues.repository import (
    INSERT_VENUE_SQL,
    UPDATE_VENUE_SQL,
    find_venue_id_by_key,
)


def correction_venue_values(
    venue: CorrectionVenueReference,
) -> dict:
    """Return canonical persistence values."""

    return {
        "venue_key": venue.venue_key,
        "canonical_name": venue.canonical_name,
        "latitude": venue.latitude,
        "longitude": venue.longitude,
        "elevation_m": venue.elevation_m,
        "iana_timezone": venue.iana_timezone,
        "country_code": venue.country_code,
        "reference_source": venue.reference_source,
        "reference_version": venue.reference_version,
        "source_fingerprint": (
            venue.source_fingerprint
        ),
    }


def synchronize_correction_venues(
    connection: Connection,
    *,
    venues: Sequence[CorrectionVenueReference],
) -> tuple[dict[str, int], int]:
    """Synchronize canonical correction venues without external IDs."""

    venue_ids: dict[str, int] = {}
    venue_rows_changed = 0

    for venue in venues:
        venue_id = find_venue_id_by_key(
            connection,
            venue_key=venue.venue_key,
        )

        values = correction_venue_values(
            venue
        )

        if venue_id is None:
            venue_id = int(
                connection.execute(
                    INSERT_VENUE_SQL,
                    values,
                ).scalar_one()
            )

            venue_rows_changed += 1

        else:
            parameters = dict(
                values
            )

            parameters["venue_id"] = venue_id

            venue_rows_changed += (
                connection.execute(
                    UPDATE_VENUE_SQL,
                    parameters,
                ).rowcount
            )

        venue_ids[
            venue.venue_key
        ] = venue_id

    if len(venue_ids) != len(venues):
        raise ValueError(
            "Duplicate canonical venue keys during "
            "correction sync"
        )

    return (
        venue_ids,
        venue_rows_changed,
    )