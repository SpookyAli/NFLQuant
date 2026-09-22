from nfl_quant.core.venues.reference_v1 import (
    REFERENCE_VERSION,
    VENUE_BY_KEY,
    VENUE_BY_STADIUM_ID,
    VENUE_KEY_BY_STADIUM_ID,
    VENUES,
    validate_reference_contract,
)

EXPECTED_IDS = {
    "ATL97",
    "BAL00",
    "BOS00",
    "BUF00",
    "CAR00",
    "CHI98",
    "CIN00",
    "CLE00",
    "DAL00",
    "DEN00",
    "DET00",
    "FRA00",
    "GER00",
    "GNB00",
    "HOU00",
    "IND00",
    "JAX00",
    "KAN00",
    "LAX01",
    "LAX97",
    "LAX99",
    "LON00",
    "LON02",
    "MEX00",
    "MIA00",
    "MIN01",
    "NAS00",
    "NOR00",
    "NYC01",
    "OAK00",
    "PHI00",
    "PHO00",
    "PIT00",
    "SAO00",
    "SEA00",
    "SFO01",
    "TAM00",
    "VEG00",
    "WAS00",
}


def test_reference_contract_is_valid() -> None:
    validate_reference_contract()


def test_reference_has_exact_historical_ids() -> None:
    assert len(VENUES) == 39
    assert set(VENUE_BY_STADIUM_ID) == EXPECTED_IDS


def test_reference_version_is_pinned() -> None:
    assert REFERENCE_VERSION == (
        "950a7cec2b577786189edfae9748a9bde58d7758"
    )


def test_denver_and_mexico_city_altitude() -> None:
    assert (
        VENUE_BY_STADIUM_ID["DEN00"].elevation_m
        > 1500
    )
    assert (
        VENUE_BY_STADIUM_ID["MEX00"].elevation_m
        > 2000
    )


def test_arizona_timezone_is_dst_independent() -> None:
    assert (
        VENUE_BY_STADIUM_ID["PHO00"].iana_timezone
        == "America/Phoenix"
    )


def test_reference_fingerprints_are_unique() -> None:
    fingerprints = {
        venue.source_fingerprint
        for venue in VENUES
    }

    assert len(fingerprints) == 39

def test_german_venues_use_canonical_iana_timezone() -> None:
    assert (
        VENUE_BY_STADIUM_ID["FRA00"].iana_timezone
        == "Europe/Berlin"
    )
    assert (
        VENUE_BY_STADIUM_ID["GER00"].iana_timezone
        == "Europe/Berlin"
    )

def test_canonical_venue_keys_are_complete_and_unique() -> None:
    assert len(
        VENUE_KEY_BY_STADIUM_ID
    ) == 39

    assert len(
        VENUE_BY_KEY
    ) == 39

    assert set(
        VENUE_BY_KEY
    ) == {
        f"venue_{index:06d}"
        for index in range(
            1,
            40,
        )
    }


def test_known_canonical_venue_keys_are_stable() -> None:
    assert (
        VENUE_BY_STADIUM_ID[
            "DEN00"
        ].venue_key
        == "venue_000010"
    )

    assert (
        VENUE_BY_STADIUM_ID[
            "LON02"
        ].venue_key
        == "venue_000023"
    )

    assert (
        VENUE_BY_STADIUM_ID[
            "SAO00"
        ].venue_key
        == "venue_000034"
    )