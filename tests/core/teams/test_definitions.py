"""Tests for canonical NFL team definitions."""

from nfl_quant.core.teams.definitions import (
    CANONICAL_TEAMS,
    NFLVERSE_TEAM_MAPPINGS,
)

EXPECTED_NFLVERSE_CODES = {
    "ARI",
    "ATL",
    "BAL",
    "BUF",
    "CAR",
    "CHI",
    "CIN",
    "CLE",
    "DAL",
    "DEN",
    "DET",
    "GB",
    "HOU",
    "IND",
    "JAX",
    "KC",
    "LA",
    "LAC",
    "LV",
    "MIA",
    "MIN",
    "NE",
    "NO",
    "NYG",
    "NYJ",
    "OAK",
    "PHI",
    "PIT",
    "SEA",
    "SF",
    "TB",
    "TEN",
    "WAS",
}


def test_canonical_registry_contains_32_franchises() -> None:
    assert len(CANONICAL_TEAMS) == 32


def test_canonical_team_codes_are_unique() -> None:
    codes = [team.team_code for team in CANONICAL_TEAMS]

    assert len(codes) == len(set(codes))


def test_nflverse_external_ids_are_unique() -> None:
    external_ids = [
        mapping.external_id
        for mapping in NFLVERSE_TEAM_MAPPINGS
    ]

    assert len(external_ids) == len(set(external_ids))


def test_every_mapping_targets_a_canonical_team() -> None:
    canonical_codes = {
        team.team_code
        for team in CANONICAL_TEAMS
    }

    assert all(
        mapping.team_code in canonical_codes
        for mapping in NFLVERSE_TEAM_MAPPINGS
    )


def test_mappings_cover_observed_nflverse_codes() -> None:
    external_ids = {
        mapping.external_id
        for mapping in NFLVERSE_TEAM_MAPPINGS
    }

    assert external_ids == EXPECTED_NFLVERSE_CODES


def test_oakland_and_las_vegas_resolve_to_same_franchise() -> None:
    mappings = {
        mapping.external_id: mapping.team_code
        for mapping in NFLVERSE_TEAM_MAPPINGS
    }

    assert mappings["OAK"] == "LV"
    assert mappings["LV"] == "LV"


def test_nflverse_rams_code_maps_to_canonical_lar() -> None:
    mappings = {
        mapping.external_id: mapping.team_code
        for mapping in NFLVERSE_TEAM_MAPPINGS
    }

    assert mappings["LA"] == "LAR"