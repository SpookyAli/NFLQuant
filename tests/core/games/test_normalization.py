"""Tests for NFL game normalization."""

from datetime import UTC, date, datetime, time

import pytest

from nfl_quant.core.games.normalization import (
    build_kickoff_at,
    normalize_game_type,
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