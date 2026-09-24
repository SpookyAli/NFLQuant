from nfl_quant.models.spread_home_margin_venue_travel_ablation.definitions import (
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
    CONTROL_COLUMNS,
    EXPERIMENT_VERSION,
    GAME_VENUE_COLUMNS,
    PRIMARY_COHORT,
    TEAM_TRAVEL_COLUMNS,
    TREATMENT_COLUMNS,
    VENUE_TRAVEL_COLUMNS,
    validate_feature_contract,
)


def test_feature_contract_is_valid() -> None:
    validate_feature_contract()


def test_experiment_version_is_frozen() -> None:
    assert EXPERIMENT_VERSION == (
        "spread_home_margin_venue_travel_context_ablation_v1"
    )


def test_control_is_exact_matrix_v1() -> None:
    assert len(
        CONTROL_COLUMNS
    ) == 120


def test_game_venue_columns_are_frozen() -> None:
    assert GAME_VENUE_COLUMNS == (
        "venue_elevation_m",
        "international_venue_flag",
    )


def test_team_travel_columns_are_frozen() -> None:
    assert TEAM_TRAVEL_COLUMNS == (
        "home_distance_from_home_anchor_km",
        "home_timezone_shift_from_home_anchor_hours",
        "home_absolute_timezone_shift_from_home_anchor_hours",
        "away_distance_from_home_anchor_km",
        "away_timezone_shift_from_home_anchor_hours",
        "away_absolute_timezone_shift_from_home_anchor_hours",
    )


def test_treatment_contract_is_exact() -> None:
    assert VENUE_TRAVEL_COLUMNS == (
        GAME_VENUE_COLUMNS
        + TEAM_TRAVEL_COLUMNS
    )

    assert len(
        VENUE_TRAVEL_COLUMNS
    ) == 8

    assert len(
        TREATMENT_COLUMNS
    ) == 128

    assert (
        TREATMENT_COLUMNS[
            :120
        ]
        == CONTROL_COLUMNS
    )

    assert (
        TREATMENT_COLUMNS[
            120:
        ]
        == VENUE_TRAVEL_COLUMNS
    )


def test_temporal_cohort_is_frozen() -> None:
    assert PRIMARY_COHORT.seasons == tuple(
        range(
            2018,
            2026,
        )
    )


def test_bootstrap_contract_is_frozen() -> None:
    assert BOOTSTRAP_RESAMPLES == 20_000
    assert BOOTSTRAP_SEED == 42