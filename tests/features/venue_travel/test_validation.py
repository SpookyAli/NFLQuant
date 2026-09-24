from datetime import UTC, datetime

from nfl_quant.features.venue_travel_context.builder import (
    build_rows,
)
from nfl_quant.features.venue_travel_context.validation import (
    LOAD_VALIDATION_GAMES_SQL,
    _timezone_shift_hours,
    validate_rows,
)

KICKOFF = datetime(
    2024,
    9,
    8,
    20,
    25,
    tzinfo=UTC,
)


VENUES = [
    {
        "venue_id": 10,
        "stadium_id": "DEN00",
        "latitude": 39.7439402,
        "longitude": -105.0201065,
        "elevation_m": 1583.586238,
        "iana_timezone": "America/Denver",
        "country_code": "US",
        "source_fingerprint": "a" * 64,
    },
    {
        "venue_id": 20,
        "stadium_id": "KAN00",
        "latitude": 39.0489275,
        "longitude": -94.4839962,
        "elevation_m": 256.8486826,
        "iana_timezone": "America/Chicago",
        "country_code": "US",
        "source_fingerprint": "b" * 64,
    },
]


GAME = {
    "game_id": 100,
    "season": 2024,
    "kickoff_at": KICKOFF,
    "home_team_id": 1,
    "away_team_id": 2,
    "neutral_site": False,
    "stadium_id": "DEN00",
}


ANCHORS = [
    {
        "team_id": 1,
        "season": 2024,
        "venue_id": 10,
        "source_fingerprint": "c" * 64,
    },
    {
        "team_id": 2,
        "season": 2024,
        "venue_id": 20,
        "source_fingerprint": "d" * 64,
    },
]

CROKE_PARK = {
    "venue_id": 40,
    "venue_key": "venue_000040",
    "stadium_id": None,
    "latitude": 53.36072,
    "longitude": -6.25172,
    "elevation_m": 8.0,
    "iana_timezone": "Europe/Dublin",
    "country_code": "IE",
    "source_fingerprint": "f" * 64,
}

def production_rows():
    venues_by_stadium_id = {
        venue["stadium_id"]: venue
        for venue in VENUES
    }

    venues_by_id = {
        venue["venue_id"]: venue
        for venue in VENUES
    }

    anchors = {
        (
            anchor["season"],
            anchor["team_id"],
        ): anchor
        for anchor in ANCHORS
    }

    return build_rows(
        [
            GAME
        ],
        venues_by_stadium_id=(
            venues_by_stadium_id
        ),
        venues_by_id=venues_by_id,
        anchors=anchors,
    )


def test_validator_accepts_valid_rows() -> None:
    game_rows, travel_rows = (
        production_rows()
    )

    report = validate_rows(
        [
            GAME
        ],
        VENUES,
        ANCHORS,
        game_rows,
        travel_rows,
    )

    assert report["violations"] == []
    assert report["target_games"] == 1
    assert report["game_venue_rows"] == 1
    assert report["team_travel_rows"] == 2


def test_validator_detects_distance_mutation() -> None:
    game_rows, travel_rows = (
        production_rows()
    )

    travel_rows[1] = dict(
        travel_rows[1]
    )

    travel_rows[1][
        "distance_from_home_anchor_km"
    ] += 10.0

    report = validate_rows(
        [
            GAME
        ],
        VENUES,
        ANCHORS,
        game_rows,
        travel_rows,
    )

    assert any(
        "wrong distance_from_home_anchor_km"
        in violation
        for violation in report[
            "violations"
        ]
    )


def test_validator_detects_fingerprint_mutation() -> None:
    game_rows, travel_rows = (
        production_rows()
    )

    game_rows[0] = dict(
        game_rows[0]
    )

    game_rows[0][
        "source_fingerprint"
    ] = "f" * 64

    report = validate_rows(
        [
            GAME
        ],
        VENUES,
        ANCHORS,
        game_rows,
        travel_rows,
    )

    assert report[
        "fingerprint_violations"
    ] >= 1

def test_validator_accepts_override_resolution() -> None:
    target_game = {
        **GAME,
        "neutral_site": True,
        "source_game_id": "synthetic_game",
        "override_venue_id": 40,
        "override_venue_key": "venue_000040",
        "override_source_fingerprint": "9" * 64,
    }

    venues = [
        *VENUES,
        CROKE_PARK,
    ]

    venues_by_stadium_id = {
        venue["stadium_id"]: venue
        for venue in venues
        if venue["stadium_id"] is not None
    }

    venues_by_id = {
        venue["venue_id"]: venue
        for venue in venues
    }

    anchors = {
        (
            anchor["season"],
            anchor["team_id"],
        ): anchor
        for anchor in ANCHORS
    }

    game_rows, travel_rows = build_rows(
        [
            target_game
        ],
        venues_by_stadium_id=(
            venues_by_stadium_id
        ),
        venues_by_id=venues_by_id,
        anchors=anchors,
    )

    report = validate_rows(
        [
            target_game
        ],
        venues,
        ANCHORS,
        game_rows,
        travel_rows,
        expected_override_map={
            "synthetic_game": "venue_000040",
        },
    )

    assert report["violations"] == []
    assert report["override_games"] == 1
    assert report["override_violations"] == 0

def test_validator_timezone_calculation_is_dst_aware() -> None:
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
        _timezone_shift_hours(
            "America/Phoenix",
            "America/Los_Angeles",
            winter,
        )
        == -1.0
    )

    assert (
        _timezone_shift_hours(
            "America/Phoenix",
            "America/Los_Angeles",
            summer,
        )
        == 0.0
    )

def test_validation_population_query_is_independent() -> None:
    sql = " ".join(
        str(
            LOAD_VALIDATION_GAMES_SQL
        ).split()
    )

    assert (
        "g.season_phase IN ( 'regular', 'postseason' )"
        in sql
    )
    assert (
        "g.game_status IN ( 'final', 'scheduled' )"
        in sql
    )
    assert "r.stadium_id" in sql
    assert "g.neutral_site" in sql
    assert "game_result" not in sql

    assert "r.source_game_id" in sql

    assert (
        "LEFT JOIN core.game_venue_override AS o"
        in sql
    )

    assert (
        "o.venue_id AS override_venue_id"
        in sql
    )

    assert (
        "override_source_fingerprint"
        in sql
    )

    assert (
        "ov.venue_key AS override_venue_key"
        in sql
    )

def test_validator_detects_wrong_frozen_override_mapping() -> None:
    target_game = {
        **GAME,
        "neutral_site": True,
        "source_game_id": "synthetic_game",
        "override_venue_id": 40,
        "override_venue_key": "venue_000040",
        "override_source_fingerprint": "9" * 64,
    }

    venues = [
        *VENUES,
        CROKE_PARK,
    ]

    venues_by_stadium_id = {
        venue["stadium_id"]: venue
        for venue in venues
        if venue["stadium_id"] is not None
    }

    venues_by_id = {
        venue["venue_id"]: venue
        for venue in venues
    }

    anchors = {
        (
            anchor["season"],
            anchor["team_id"],
        ): anchor
        for anchor in ANCHORS
    }

    game_rows, travel_rows = build_rows(
        [
            target_game
        ],
        venues_by_stadium_id=(
            venues_by_stadium_id
        ),
        venues_by_id=venues_by_id,
        anchors=anchors,
    )

    report = validate_rows(
        [
            target_game
        ],
        venues,
        ANCHORS,
        game_rows,
        travel_rows,
        expected_override_map={
            "synthetic_game": "venue_000041",
        },
    )

    assert report[
        "override_violations"
    ] == 1

    assert any(
        "frozen source-game venue mapping mismatch"
        in violation
        for violation in report[
            "violations"
        ]
    )