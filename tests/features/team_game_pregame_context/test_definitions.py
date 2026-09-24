from nfl_quant.features.team_game_availability.definitions import (
    PREDICTORS as AVAILABILITY_PREDICTORS,
)
from nfl_quant.features.team_game_availability.definitions import (
    VERSION as AVAILABILITY_VERSION,
)
from nfl_quant.features.team_game_pregame_context.definitions import (
    DIAGNOSTIC_FIELDS,
    FIELDS,
    KEY,
    TEAM_CONTEXT_PREDICTORS,
    UPSTREAM_FINGERPRINT_FIELDS,
    VERSION,
    validate_contract,
)
from nfl_quant.features.team_game_qb_context.definitions import (
    PREDICTIVE_FEATURE_COLUMNS as QB_PREDICTORS,
)
from nfl_quant.features.team_game_qb_context.definitions import (
    QB_CONTEXT_VERSION,
)
from nfl_quant.features.team_game_rest_context.definitions import (
    PREDICTORS as REST_PREDICTORS,
)
from nfl_quant.features.team_game_rest_context.definitions import (
    VERSION as REST_CONTEXT_VERSION,
)
from nfl_quant.features.venue_travel_context.definitions import (
    GAME_VENUE_PREDICTORS,
    GAME_VENUE_VERSION,
    TEAM_TRAVEL_PREDICTORS,
    TEAM_TRAVEL_VERSION,
)


def test_version_is_frozen() -> None:
    assert (
        VERSION
        == "team_game_pregame_context_v1"
    )


def test_key_is_frozen() -> None:
    assert KEY == (
        "game_id",
        "team_id",
        "feature_version",
    )


def test_upstream_versions_are_expected() -> None:
    assert (
        QB_CONTEXT_VERSION
        == "qb_starter_context_v1"
    )

    assert (
        AVAILABILITY_VERSION
        == "team_game_availability_v1"
    )

    assert (
        REST_CONTEXT_VERSION
        == "team_game_rest_context_v1"
    )

    assert (
        TEAM_TRAVEL_VERSION
        == "team_game_travel_context_v1"
    )

    assert (
        GAME_VENUE_VERSION
        == "game_venue_context_v1"
    )


def test_team_context_predictor_count_is_exactly_23() -> None:
    assert (
        len(
            TEAM_CONTEXT_PREDICTORS
        )
        == 23
    )

    assert (
        len(
            set(
                TEAM_CONTEXT_PREDICTORS
            )
        )
        == 23
    )


def test_team_context_predictor_block_order_is_frozen() -> None:
    assert TEAM_CONTEXT_PREDICTORS == (
        *QB_PREDICTORS,
        *AVAILABILITY_PREDICTORS,
        *REST_PREDICTORS,
        *TEAM_TRAVEL_PREDICTORS,
    )


def test_predictor_subblock_counts_are_frozen() -> None:
    assert (
        len(
            QB_PREDICTORS
        )
        == 6
    )

    assert (
        len(
            AVAILABILITY_PREDICTORS
        )
        == 9
    )

    assert (
        len(
            REST_PREDICTORS
        )
        == 5
    )

    assert (
        len(
            TEAM_TRAVEL_PREDICTORS
        )
        == 3
    )


def test_exact_predictor_order_is_frozen() -> None:
    assert TEAM_CONTEXT_PREDICTORS == (
        "qb1_changed_from_previous_game",
        "qb1_prior_team_games",
        "qb1_prior_season_games",
        "qb1_consecutive_team_games",
        "team_qb1_changes_season_prior",
        "qb1_season_share_prior",
        "listed_player_count",
        "report_status_known_count",
        "report_out_count",
        "report_doubtful_count",
        "report_questionable_count",
        "practice_status_known_count",
        "practice_dnp_count",
        "practice_limited_count",
        "practice_full_count",
        "rest_hours_since_previous_kickoff",
        "short_rest_flag",
        "extended_rest_flag",
        "games_in_prior_14_days",
        "games_in_prior_21_days",
        "distance_from_home_anchor_km",
        "timezone_shift_from_home_anchor_hours",
        "absolute_timezone_shift_from_home_anchor_hours",
    )


def test_game_venue_predictors_are_not_duplicated_into_team_context() -> None:
    assert GAME_VENUE_PREDICTORS == (
        "venue_elevation_m",
        "international_venue_flag",
    )

    assert not (
        set(
            GAME_VENUE_PREDICTORS
        )
        & set(
            TEAM_CONTEXT_PREDICTORS
        )
    )


def test_diagnostic_fields_are_not_predictors() -> None:
    expected = (
        "qb1_player_id",
        "qb1_resolution_status",
        "qb1_candidate_count",
        "availability_coverage_status",
        "availability_source_time_basis",
        "anchor_venue_id",
        "target_venue_id",
    )

    assert (
        DIAGNOSTIC_FIELDS
        == expected
    )

    assert not (
        set(
            DIAGNOSTIC_FIELDS
        )
        & set(
            TEAM_CONTEXT_PREDICTORS
        )
    )


def test_upstream_fingerprint_fields_are_frozen() -> None:
    assert UPSTREAM_FINGERPRINT_FIELDS == (
        "qb_source_fingerprint",
        "availability_source_fingerprint",
        "rest_source_fingerprint",
        "travel_source_fingerprint",
        "game_venue_source_fingerprint",
    )

    assert not (
        set(
            UPSTREAM_FINGERPRINT_FIELDS
        )
        & set(
            TEAM_CONTEXT_PREDICTORS
        )
    )


def test_fields_include_identity_versions_and_predictors() -> None:
    for field in (
        "game_id",
        "team_id",
        "opponent_team_id",
        "is_home",
        "season",
        "target_kickoff_at",
        "feature_version",
        "qb_context_feature_version",
        "availability_feature_version",
        "rest_context_feature_version",
        "travel_context_feature_version",
        "game_venue_feature_version",
        "source_fingerprint",
    ):
        assert (
            field
            in FIELDS
        )

    for field in TEAM_CONTEXT_PREDICTORS:
        assert (
            field
            in FIELDS
        )

    for field in DIAGNOSTIC_FIELDS:
        assert (
            field
            in FIELDS
        )

    for field in UPSTREAM_FINGERPRINT_FIELDS:
        assert (
            field
            in FIELDS
        )


def test_fields_are_unique() -> None:
    assert (
        len(
            FIELDS
        )
        == len(
            set(
                FIELDS
            )
        )
    )


def test_validate_contract_passes() -> None:
    validate_contract()