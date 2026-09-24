from nfl_quant.core.venues.correction_reference_v1 import (
    CORRECTION_VENUE_BY_KEY,
)
from nfl_quant.core.venues.correction_repository import (
    correction_venue_values,
)


def test_correction_venue_values_preserve_provenance() -> None:
    venue = CORRECTION_VENUE_BY_KEY[
        "venue_000040"
    ]

    values = correction_venue_values(
        venue
    )

    assert values["venue_key"] == (
        "venue_000040"
    )

    assert values["canonical_name"] == (
        "Croke Park"
    )

    assert values["latitude"] == (
        venue.latitude
    )

    assert values["longitude"] == (
        venue.longitude
    )

    assert values["elevation_m"] == (
        venue.elevation_m
    )

    assert values["iana_timezone"] == (
        "Europe/Dublin"
    )

    assert values["country_code"] == "IE"

    assert values["reference_source"] == (
        venue.reference_source
    )

    assert values["reference_version"] == (
        venue.reference_version
    )

    assert values["source_fingerprint"] == (
        venue.source_fingerprint
    )


def test_correction_venue_values_do_not_claim_external_id() -> None:
    venue = CORRECTION_VENUE_BY_KEY[
        "venue_000042"
    ]

    values = correction_venue_values(
        venue
    )

    assert "stadium_id" not in values
    assert "external_id" not in values
    assert "source_id" not in values