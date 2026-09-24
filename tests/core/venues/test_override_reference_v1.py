from nfl_quant.core.venues.override_reference_v1 import (
    EXPECTED_OVERRIDE_MAP,
    GAME_VENUE_OVERRIDE_BY_SOURCE_GAME,
    GAME_VENUE_OVERRIDES,
    REASON_CODE,
    validate_override_reference_contract,
)


def test_override_reference_contract_is_valid() -> None:
    validate_override_reference_contract()


def test_override_reference_has_exact_seven_games() -> None:
    assert len(
        GAME_VENUE_OVERRIDES
    ) == 7

    assert len(
        GAME_VENUE_OVERRIDE_BY_SOURCE_GAME
    ) == 7


def test_override_reference_has_exact_mapping() -> None:
    actual = {
        override.source_game_id: override.venue_key
        for override in GAME_VENUE_OVERRIDES
    }

    assert actual == EXPECTED_OVERRIDE_MAP


def test_override_reference_uses_one_reason_code() -> None:
    assert {
        override.reason_code
        for override in GAME_VENUE_OVERRIDES
    } == {
        REASON_CODE,
    }


def test_override_reference_fingerprints_are_unique() -> None:
    fingerprints = {
        override.source_fingerprint
        for override in GAME_VENUE_OVERRIDES
    }

    assert len(
        fingerprints
    ) == 7