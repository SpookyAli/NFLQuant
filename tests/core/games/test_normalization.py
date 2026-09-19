"""Tests for NFL game normalization."""

from datetime import UTC, date, datetime, time

import pytest

from nfl_quant.core.games.normalization import (
    build_kickoff_at,
    derive_game_status,
    normalize_game_type,
    normalize_neutral_site,
)


def test_regular_season_game_type() -> None:
    phase = normalize_game_type("REG")

    assert phase.season_phase == "regular"
    assert phase.round_code is None


@pytest.mark.parametrize(
    ("game_type", "round_code"),
    [
        ("WC", "WC"),
        ("DIV", "DIV"),
        ("CON", "CON"),
        ("SB", "SB"),
    ],
)
def test_postseason_game_types(
    game_type: str,
    round_code: str,
) -> None:
    phase = normalize_game_type(game_type)

    assert phase.season_phase == "postseason"
    assert phase.round_code == round_code


def test_unknown_game_type_is_rejected() -> None:
    with pytest.raises(
        ValueError,
        match="Unsupported NFLverse game_type",
    ):
        normalize_game_type("UNKNOWN")


def test_kickoff_converts_eastern_daylight_time_to_utc() -> None:
    kickoff = build_kickoff_at(
        date(2018, 9, 6),
        time(20, 20),
    )

    assert kickoff == datetime(
        2018,
        9,
        7,
        0,
        20,
        tzinfo=UTC,
    )


def test_kickoff_converts_eastern_standard_time_to_utc() -> None:
    kickoff = build_kickoff_at(
        date(2018, 12, 9),
        time(13, 0),
    )

    assert kickoff == datetime(
        2018,
        12,
        9,
        18,
        0,
        tzinfo=UTC,
    )


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("Home", False),
        ("Neutral", True),
    ],
)
def test_location_normalization(
    location: str,
    expected: bool,
) -> None:
    assert normalize_neutral_site(location) is expected


def test_unknown_location_is_rejected() -> None:
    with pytest.raises(
        ValueError,
        match="Unsupported NFLverse location",
    ):
        normalize_neutral_site("UNKNOWN")


def test_completed_scores_produce_final_status() -> None:
    assert derive_game_status(24, 17) == "final"


def test_missing_scores_produce_scheduled_status() -> None:
    assert derive_game_status(None, None) == "scheduled"


@pytest.mark.parametrize(
    ("home_score", "away_score"),
    [
        (24, None),
        (None, 17),
    ],
)
def test_partial_score_is_rejected(
    home_score: int | None,
    away_score: int | None,
) -> None:
    with pytest.raises(
        ValueError,
        match="partially populated score",
    ):
        derive_game_status(
            home_score,
            away_score,
        )