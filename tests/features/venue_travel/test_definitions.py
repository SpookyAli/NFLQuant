from nfl_quant.features.venue_travel_context.definitions import (
    ANCHOR_DERIVATION_METHOD,
    EARTH_RADIUS_KM,
    GAME_VENUE_PREDICTORS,
    GAME_VENUE_VERSION,
    TEAM_TRAVEL_PREDICTORS,
    TEAM_TRAVEL_VERSION,
)


def test_frozen_versions() -> None:
    assert (
        GAME_VENUE_VERSION
        == "game_venue_context_v1"
    )
    assert (
        TEAM_TRAVEL_VERSION
        == "team_game_travel_context_v1"
    )


def test_game_venue_predictor_contract() -> None:
    assert GAME_VENUE_PREDICTORS == (
        "venue_elevation_m",
        "international_venue_flag",
    )


def test_team_travel_predictor_contract() -> None:
    assert TEAM_TRAVEL_PREDICTORS == (
        "distance_from_home_anchor_km",
        "timezone_shift_from_home_anchor_hours",
        (
            "absolute_timezone_shift_"
            "from_home_anchor_hours"
        ),
    )


def test_anchor_contract() -> None:
    assert ANCHOR_DERIVATION_METHOD == (
        "unique_non_neutral_home_venue_v1"
    )


def test_earth_radius_is_frozen() -> None:
    assert EARTH_RADIUS_KM == 6371.0088