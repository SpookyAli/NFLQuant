"""Persistence operations for canonical Venue V1."""

from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.engine import Connection

from nfl_quant.core.venues.reference_v1 import (
    REFERENCE_SOURCE,
    REFERENCE_VERSION,
    VenueReference,
)

FIND_SOURCE_SQL = text(
    """
    SELECT source_id
    FROM meta.source
    WHERE source_code = :source_code
    """
)


FIND_VENUE_ID_BY_KEY_SQL = text(
    """
    SELECT venue_id
    FROM core.venue
    WHERE venue_key = :venue_key
    """
)


INSERT_VENUE_SQL = text(
    """
    INSERT INTO core.venue (
        venue_key,
        canonical_name,
        latitude,
        longitude,
        elevation_m,
        iana_timezone,
        country_code,
        reference_source,
        reference_version,
        source_fingerprint
    )
    VALUES (
        :venue_key,
        :canonical_name,
        :latitude,
        :longitude,
        :elevation_m,
        :iana_timezone,
        :country_code,
        :reference_source,
        :reference_version,
        :source_fingerprint
    )
    RETURNING venue_id
    """
)


UPDATE_VENUE_SQL = text(
    """
    UPDATE core.venue
    SET
        canonical_name = :canonical_name,
        latitude = :latitude,
        longitude = :longitude,
        elevation_m = :elevation_m,
        iana_timezone = :iana_timezone,
        country_code = :country_code,
        reference_source = :reference_source,
        reference_version = :reference_version,
        source_fingerprint = :source_fingerprint,
        updated_at = CURRENT_TIMESTAMP
    WHERE venue_id = :venue_id
      AND (
          canonical_name
              IS DISTINCT FROM :canonical_name
          OR latitude
              IS DISTINCT FROM :latitude
          OR longitude
              IS DISTINCT FROM :longitude
          OR elevation_m
              IS DISTINCT FROM :elevation_m
          OR iana_timezone
              IS DISTINCT FROM :iana_timezone
          OR country_code
              IS DISTINCT FROM :country_code
          OR reference_source
              IS DISTINCT FROM :reference_source
          OR reference_version
              IS DISTINCT FROM :reference_version
          OR source_fingerprint
              IS DISTINCT FROM :source_fingerprint
      )
    """
)


UPSERT_EXTERNAL_ID_SQL = text(
    """
    INSERT INTO core.venue_external_id (
        venue_id,
        source_id,
        external_id,
        external_name
    )
    VALUES (
        :venue_id,
        :source_id,
        :external_id,
        :external_name
    )
    ON CONFLICT (source_id, external_id)
    DO UPDATE SET
        venue_id = EXCLUDED.venue_id,
        external_name = EXCLUDED.external_name
    WHERE
        core.venue_external_id.venue_id
            IS DISTINCT FROM EXCLUDED.venue_id
        OR core.venue_external_id.external_name
            IS DISTINCT FROM EXCLUDED.external_name
    """
)


def get_source_id(
    connection: Connection,
    source_code: str,
) -> int:
    """Resolve one registered source."""

    source_id = connection.execute(
        FIND_SOURCE_SQL,
        {
            "source_code": source_code,
        },
    ).scalar_one_or_none()

    if source_id is None:
        raise ValueError(
            f"Source is not registered: {source_code}"
        )

    return int(
        source_id
    )


def venue_values(
    venue: VenueReference,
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
        "reference_source": REFERENCE_SOURCE,
        "reference_version": REFERENCE_VERSION,
        "source_fingerprint": (
            venue.source_fingerprint
        ),
    }


def find_venue_id_by_key(
    connection: Connection,
    *,
    venue_key: str,
) -> int | None:
    """Resolve one canonical venue by immutable venue key."""

    venue_id = connection.execute(
        FIND_VENUE_ID_BY_KEY_SQL,
        {
            "venue_key": venue_key,
        },
    ).scalar_one_or_none()

    if venue_id is None:
        return None

    return int(
        venue_id
    )


def synchronize_venues(
    connection: Connection,
    *,
    source_id: int,
    venues: Sequence[VenueReference],
) -> tuple[dict[str, int], int, int]:
    """Synchronize canonical venues and NFLverse mappings."""

    venue_ids: dict[str, int] = {}
    venue_rows_changed = 0
    mapping_rows_changed = 0

    for venue in venues:
        venue_id = find_venue_id_by_key(
            connection,
            venue_key=venue.venue_key,
        )

        values = venue_values(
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

            # venue_key is canonical identity and is deliberately
            # not mutated by UPDATE_VENUE_SQL.
            parameters["venue_id"] = venue_id

            venue_rows_changed += (
                connection.execute(
                    UPDATE_VENUE_SQL,
                    parameters,
                ).rowcount
            )

        mapping_rows_changed += (
            connection.execute(
                UPSERT_EXTERNAL_ID_SQL,
                {
                    "venue_id": venue_id,
                    "source_id": source_id,
                    "external_id": venue.stadium_id,
                    # The canonical name is not claimed to be
                    # the historical NFLverse display name.
                    "external_name": None,
                },
            ).rowcount
        )

        venue_ids[
            venue.stadium_id
        ] = venue_id

    if len(
        venue_ids
    ) != len(
        venues
    ):
        raise ValueError(
            "Duplicate stadium IDs during venue sync"
        )

    return (
        venue_ids,
        venue_rows_changed,
        mapping_rows_changed,
    )