from datetime import UTC, datetime

import pytest

from nfl_quant.features.venue_travel_context.builder import (
    build_game_venue_row,
    build_rows,
)

KICKOFF = datetime(
    2024,
    9,
    8,
    20,
    25,
    tzinfo=UTC,
)


DENVER = {
    "venue_id": 10,
    "stadium_id": "DEN00",
    "latitude": 39.7439402,
    "longitude": -105.0201065,
    "elevation_m": 1583.586238,
    "iana_timezone": "America/Denver",
    "country_code": "US",
    "source_fingerprint": "a" * 64,
}

KANSAS_CITY = {
    "venue_id": 20,
    "stadium_id": "KAN00",
    "latitude": 39.0489275,
    "longitude": -94.4839962,
    "elevation_m": 256.8486826,
    "iana_timezone": "America/Chicago",
    "country_code": "US",
    "source_fingerprint": "b" * 64,
}

LONDON = {
    "venue_id": 30,
    "stadium_id": "LON00",
    "latitude": 51.5559836,
    "longitude": -0.2795903,
    "elevation_m": 45.40415808,
    "iana_timezone": "Europe/London",
    "country_code": "GB",
    "source_fingerprint": "c" * 64,
}

CROKE_PARK = {
    "venue_id": 40,
    "stadium_id": None,
    "latitude": 53.36072,
    "longitude": -6.25172,
    "elevation_m": 8.0,
    "iana_timezone": "Europe/Dublin",
    "country_code": "IE",
    "source_fingerprint": "f" * 64,
}

def game(
    *,
    stadium_id: str = "DEN00",
) -> dict:
    return {
        "game_id": 100,
        "season": 2024,
        "kickoff_at": KICKOFF,
        "home_team_id": 1,
        "away_team_id": 2,
        "stadium_id": stadium_id,
    }


def anchors() -> dict:
    return {
        (
            2024,
            1,
        ): {
            "team_id": 1,
            "season": 2024,
            "venue_id": 10,
            "source_fingerprint": "d" * 64,
        },
        (
            2024,
            2,
        ): {
            "team_id": 2,
            "season": 2024,
            "venue_id": 20,
            "source_fingerprint": "e" * 64,
        },
    }


def test_builder_creates_one_game_and_two_team_rows() -> None:
    game_rows, travel_rows = build_rows(
        [
            game()
        ],
        venues_by_stadium_id={
            "DEN00": DENVER,
            "KAN00": KANSAS_CITY,
        },
        venues_by_id={
            10: DENVER,
            20: KANSAS_CITY,
        },
        anchors=anchors(),
    )

    assert len(game_rows) == 1
    assert len(travel_rows) == 2

    game_row = game_rows[0]

    assert (
        game_row["venue_id"]
        == 10
    )
    assert (
        game_row[
            "international_venue_flag"
        ]
        is False
    )

    home = next(
        row
        for row in travel_rows
        if row["is_home"] is True
    )

    away = next(
        row
        for row in travel_rows
        if row["is_home"] is False
    )

    assert (
        home[
            "distance_from_home_anchor_km"
        ]
        == 0.0
    )
    assert (
        home[
            "timezone_shift_from_home_anchor_hours"
        ]
        == 0.0
    )

    assert (
        away[
            "distance_from_home_anchor_km"
        ]
        > 800.0
    )
    assert (
        away[
            "timezone_shift_from_home_anchor_hours"
        ]
        == -1.0
    )
    assert (
        away[
            "absolute_timezone_shift_from_home_anchor_hours"
        ]
        == 1.0
    )


def test_international_game_flag() -> None:
    row = build_game_venue_row(
        game(
            stadium_id="LON00"
        ),
        LONDON,
    )

    assert (
        row[
            "international_venue_flag"
        ]
        is True
    )


def test_unmapped_target_stadium_fails() -> None:
    with pytest.raises(
        ValueError,
        match="unmapped stadium_id",
    ):
        build_rows(
            [
                game(
                    stadium_id="UNKNOWN"
                )
            ],
            venues_by_stadium_id={
                "DEN00": DENVER,
            },
            venues_by_id={
                10: DENVER,
                20: KANSAS_CITY,
            },
            anchors=anchors(),
        )


def test_missing_team_anchor_fails() -> None:
    incomplete = anchors()

    del incomplete[
        (
            2024,
            2,
        )
    ]

    with pytest.raises(
        ValueError,
        match="missing team-season venue anchor",
    ):
        build_rows(
            [
                game()
            ],
            venues_by_stadium_id={
                "DEN00": DENVER,
            },
            venues_by_id={
                10: DENVER,
                20: KANSAS_CITY,
            },
            anchors=incomplete,
        )


def test_builder_fingerprints_are_deterministic() -> None:
    kwargs = {
        "venues_by_stadium_id": {
            "DEN00": DENVER,
        },
        "venues_by_id": {
            10: DENVER,
            20: KANSAS_CITY,
        },
        "anchors": anchors(),
    }

    first_game, first_travel = (
        build_rows(
            [
                game()
            ],
            **kwargs,
        )
    )

    second_game, second_travel = (
        build_rows(
            [
                game()
            ],
            **kwargs,
        )
    )

    assert (
        first_game[0]["source_fingerprint"]
        == second_game[0]["source_fingerprint"]
    )

    assert [
        row["source_fingerprint"]
        for row in first_travel
    ] == [
        row["source_fingerprint"]
        for row in second_travel
    ]


def test_override_wins_over_raw_stadium_mapping() -> None:
    target_game = game(
        stadium_id="DEN00"
    )

    target_game[
        "override_venue_id"
    ] = 40

    target_game[
        "override_source_fingerprint"
    ] = "9" * 64

    game_rows, travel_rows = build_rows(
        [
            target_game
        ],
        venues_by_stadium_id={
            "DEN00": DENVER,
            "KAN00": KANSAS_CITY,
        },
        venues_by_id={
            10: DENVER,
            20: KANSAS_CITY,
            40: CROKE_PARK,
        },
        anchors=anchors(),
    )

    assert len(
        game_rows
    ) == 1

    assert len(
        travel_rows
    ) == 2

    assert (
        game_rows[0]["venue_id"]
        == 40
    )

    assert (
        game_rows[0][
            "international_venue_flag"
        ]
        is True
    )

    assert all(
        row[
            "target_venue_id"
        ]
        == 40
        for row in travel_rows
    )

    home = next(
        row
        for row in travel_rows
        if row["is_home"] is True
    )

    assert (
        home[
            "distance_from_home_anchor_km"
        ]
        > 0.0
    )


def test_raw_fallback_fingerprint_is_unchanged_by_null_override_fields() -> None:
    original_game = game()

    projected_game = {
        **original_game,
        "override_venue_id": None,
        "override_source_fingerprint": None,
    }

    kwargs = {
        "venues_by_stadium_id": {
            "DEN00": DENVER,
        },
        "venues_by_id": {
            10: DENVER,
            20: KANSAS_CITY,
        },
        "anchors": anchors(),
    }

    original_rows, original_travel = (
        build_rows(
            [
                original_game
            ],
            **kwargs,
        )
    )

    projected_rows, projected_travel = (
        build_rows(
            [
                projected_game
            ],
            **kwargs,
        )
    )

    assert (
        original_rows[0][
            "source_fingerprint"
        ]
        == projected_rows[0][
            "source_fingerprint"
        ]
    )

    assert [
        row["source_fingerprint"]
        for row in original_travel
    ] == [
        row["source_fingerprint"]
        for row in projected_travel
    ]