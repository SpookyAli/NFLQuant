from nfl_quant.core.venues.reference_v1 import (
    REFERENCE_SOURCE,
    REFERENCE_VERSION,
    VENUE_BY_STADIUM_ID,
)
from nfl_quant.core.venues.repository import (
    FIND_VENUE_ID_BY_KEY_SQL,
    INSERT_VENUE_SQL,
    UPDATE_VENUE_SQL,
    UPSERT_EXTERNAL_ID_SQL,
    venue_values,
)


def test_venue_values_preserve_reference_provenance() -> None:
    venue = VENUE_BY_STADIUM_ID["DEN00"]

    values = venue_values(
        venue
    )

    assert (
        values["venue_key"]
        == "venue_000010"
    )

    assert values["canonical_name"] == (
        "Empower Field at Mile High"
    )
    assert values["latitude"] == venue.latitude
    assert values["longitude"] == venue.longitude
    assert values["elevation_m"] == (
        venue.elevation_m
    )
    assert values["iana_timezone"] == (
        "America/Denver"
    )
    assert values["country_code"] == "US"
    assert values["reference_source"] == (
        REFERENCE_SOURCE
    )
    assert values["reference_version"] == (
        REFERENCE_VERSION
    )
    assert values["source_fingerprint"] == (
        venue.source_fingerprint
    )


def test_venue_update_is_semantically_idempotent() -> None:
    sql = " ".join(
        str(UPDATE_VENUE_SQL).split()
    )

    assert "IS DISTINCT FROM" in sql
    assert (
        "updated_at = CURRENT_TIMESTAMP"
        in sql
    )


def test_external_mapping_update_is_null_safe() -> None:
    sql = " ".join(
        str(UPSERT_EXTERNAL_ID_SQL).split()
    )

    assert (
        "ON CONFLICT (source_id, external_id)"
        in sql
    )
    assert "IS DISTINCT FROM" in sql

def test_canonical_venue_lookup_uses_venue_key() -> None:
    sql = " ".join(
        str(
            FIND_VENUE_ID_BY_KEY_SQL
        ).split()
    )

    assert "FROM core.venue" in sql
    assert "venue_key = :venue_key" in sql
    assert "venue_external_id" not in sql


def test_venue_insert_persists_canonical_key() -> None:
    sql = " ".join(
        str(
            INSERT_VENUE_SQL
        ).split()
    )

    assert "venue_key" in sql
    assert ":venue_key" in sql