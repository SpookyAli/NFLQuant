from nfl_quant.core.venues.correction_reference_v1 import (
    CORRECTION_VENUE_BY_KEY,
    CORRECTION_VENUES,
    validate_correction_reference_contract,
)


def test_correction_reference_contract_is_valid() -> None:
    validate_correction_reference_contract()


def test_correction_reference_has_exact_keys() -> None:
    assert set(
        CORRECTION_VENUE_BY_KEY
    ) == {
        "venue_000040",
        "venue_000041",
        "venue_000042",
    }


def test_correction_reference_geography_is_frozen() -> None:
    croke = CORRECTION_VENUE_BY_KEY[
        "venue_000040"
    ]

    assert croke.canonical_name == "Croke Park"
    assert croke.latitude == 53.36072
    assert croke.longitude == -6.25172
    assert croke.elevation_m == 8.0
    assert croke.iana_timezone == "Europe/Dublin"
    assert croke.country_code == "IE"

    berlin = CORRECTION_VENUE_BY_KEY[
        "venue_000041"
    ]

    assert berlin.canonical_name == (
        "Olympiastadion Berlin"
    )
    assert berlin.latitude == 52.514722
    assert berlin.longitude == 13.239444
    assert berlin.elevation_m == 66.0
    assert berlin.iana_timezone == "Europe/Berlin"
    assert berlin.country_code == "DE"

    madrid = CORRECTION_VENUE_BY_KEY[
        "venue_000042"
    ]

    assert madrid.canonical_name == (
        "Santiago Bernabéu Stadium"
    )
    assert madrid.latitude == 40.45306
    assert madrid.longitude == -3.68835
    assert madrid.elevation_m == 714.0
    assert madrid.iana_timezone == "Europe/Madrid"
    assert madrid.country_code == "ES"


def test_correction_reference_fingerprints_are_unique() -> None:
    fingerprints = {
        venue.source_fingerprint
        for venue in CORRECTION_VENUES
    }

    assert len(
        fingerprints
    ) == 3