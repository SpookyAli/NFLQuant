"""Exact reviewed registry and non-coercing value semantics."""

import pytest

from nfl_quant.ingestion.nflverse.pbp_identity_contract import (
    DERIVED_FIELDS,
    EVENT_FIELDS,
    EXCLUSIONS,
    FIELDS,
    VERSION,
    unexpected_identity_key,
    value_state,
)


def test_exact_registry_and_version():
    assert VERSION == "nflverse_pbp_player_identifier_surface_v1"
    assert len(EVENT_FIELDS) == 42 and len(DERIVED_FIELDS) == 6
    assert len(FIELDS) == len(set(FIELDS)) == 48
    assert "lateral_sack_player_id" in EVENT_FIELDS
    assert not set(FIELDS) & EXCLUSIONS
    assert set(DERIVED_FIELDS) == {
        "passer_id",
        "receiver_id",
        "rusher_id",
        "fantasy_id",
        "fantasy_player_id",
        "id",
    }


@pytest.mark.parametrize(
    "value,state",
    [
        (None, "NULL"),
        ("", "EMPTY"),
        ("00-0000001", "STANDARD_GSIS"),
        ("legacy-0001", "LEGACY_OR_NONSTANDARD_IDENTIFIER"),
        (" 00-0000001 ", "LEGACY_OR_NONSTANDARD_IDENTIFIER"),
        ("00-0000001;00-0000002", "LEGACY_OR_NONSTANDARD_IDENTIFIER"),
        (1, "INVALID_TYPE"),
        (False, "INVALID_TYPE"),
        (1.0, "INVALID_TYPE"),
        ([], "UNSUPPORTED_COMPLEX_VALUE"),
        ({}, "UNSUPPORTED_COMPLEX_VALUE"),
    ],
)
def test_states_preserve_source_values(value, state):
    assert value_state(value) == state


def test_missing_is_not_null():
    assert value_state() == "MISSING" and value_state(None) == "NULL"


@pytest.mark.parametrize("key", [*FIELDS, *EXCLUSIONS, "passer_player_name", "home_team", "desc"])
def test_reviewed_keys(key):
    assert not unexpected_identity_key(key)


@pytest.mark.parametrize(
    "key", ["new_player_id", "espn_id", "unknown_player", "new_id", "ESPN_ID", "other_gsis"]
)
def test_drift_does_not_extend_registry(key):
    assert unexpected_identity_key(key) and key not in FIELDS
