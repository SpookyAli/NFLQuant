from nfl_quant.models.spread_home_margin_rest_ablation.definitions import (
    CONTROL_COLUMNS,
    PRIMARY_COHORT,
    REST_CONTEXT_COLUMNS,
    REST_CONTEXT_VERSION,
    TREATMENT_COLUMNS,
    validate_feature_contract,
)


def test_rest_ablation_feature_contract() -> None:
    validate_feature_contract()

    assert len(CONTROL_COLUMNS) == 120
    assert len(REST_CONTEXT_COLUMNS) == 10
    assert len(TREATMENT_COLUMNS) == 130

    assert REST_CONTEXT_COLUMNS == (
        "home_rest_hours_since_previous_kickoff",
        "home_short_rest_flag",
        "home_extended_rest_flag",
        "home_games_in_prior_14_days",
        "home_games_in_prior_21_days",
        "away_rest_hours_since_previous_kickoff",
        "away_short_rest_flag",
        "away_extended_rest_flag",
        "away_games_in_prior_14_days",
        "away_games_in_prior_21_days",
    )


def test_rest_ablation_uses_rest_context_v1() -> None:
    assert REST_CONTEXT_VERSION == "team_game_rest_context_v1"


def test_primary_cohort_is_frozen() -> None:
    assert PRIMARY_COHORT.name == "primary_canonical_chronology"
    assert PRIMARY_COHORT.seasons == tuple(range(2018, 2026))
    assert PRIMARY_COHORT.seasons[1:] == tuple(range(2019, 2026))


def test_treatment_does_not_contain_other_contexts() -> None:
    forbidden = (
        "qb1_",
        "availability",
        "injury",
        "market",
        "spread_line",
        "total_line",
    )

    for column in REST_CONTEXT_COLUMNS:
        assert not any(
            token in column
            for token in forbidden
        )