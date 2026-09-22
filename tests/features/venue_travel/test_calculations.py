from datetime import UTC, datetime

import pytest

from nfl_quant.features.venue_travel_context.calculations import (
    haversine_km,
    timezone_shift_hours,
)


def test_haversine_same_point_is_zero() -> None:
    assert (
        haversine_km(
            39.7439402,
            -105.0201065,
            39.7439402,
            -105.0201065,
        )
        == 0.0
    )


def test_haversine_cross_country_is_plausible() -> None:
    distance = haversine_km(
        40.813507465,
        -74.074342406,
        33.953485,
        -118.3390307,
    )

    assert 3900.0 < distance < 4000.0


def test_timezone_shift_is_dst_aware() -> None:
    winter = datetime(
        2025,
        1,
        15,
        12,
        tzinfo=UTC,
    )

    summer = datetime(
        2025,
        7,
        15,
        12,
        tzinfo=UTC,
    )

    assert (
        timezone_shift_hours(
            "America/Phoenix",
            "America/Los_Angeles",
            winter,
        )
        == -1.0
    )

    assert (
        timezone_shift_hours(
            "America/Phoenix",
            "America/Los_Angeles",
            summer,
        )
        == 0.0
    )


def test_timezone_shift_rejects_naive_timestamp() -> None:
    with pytest.raises(
        ValueError,
        match="timezone-aware",
    ):
        timezone_shift_hours(
            "America/Denver",
            "America/Chicago",
            datetime(
                2025,
                9,
                1,
                12,
            ),
        )


def test_haversine_rejects_invalid_latitude() -> None:
    with pytest.raises(
        ValueError,
        match="latitude_a",
    ):
        haversine_km(
            91.0,
            0.0,
            0.0,
            0.0,
        )