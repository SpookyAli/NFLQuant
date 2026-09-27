"""Freeze predictor identity, order, uniqueness, and population declarations."""

import pytest

from nfl_quant.features.team_game_pregame_context.definitions import DIAGNOSTIC_FIELDS
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation import definitions as d

FIELDS = (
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


def test_contract():
    d.validate_feature_contract()
    assert d.EXPERIMENT_VERSION == "spread_home_margin_combined_pregame_context_ablation_v1"
    assert d.GAME_MODEL_MATRIX_VERSION == "game_matrix_v1"
    assert d.CONTEXT_VERSION == "team_game_pregame_context_v1"
    assert d.GAME_VENUE_VERSION == "game_venue_context_v1"
    assert d.TEAM_CONTEXT_PREDICTORS == FIELDS
    assert d.GAME_VENUE_COLUMNS == ("venue_elevation_m", "international_venue_flag")
    assert d.HOME_CONTEXT_COLUMNS == tuple(f"home_{f}" for f in FIELDS)
    assert d.AWAY_CONTEXT_COLUMNS == tuple(f"away_{f}" for f in FIELDS)
    assert d.ADDED_COLUMNS == (
        *d.GAME_VENUE_COLUMNS,
        *d.HOME_CONTEXT_COLUMNS,
        *d.AWAY_CONTEXT_COLUMNS,
    )
    assert tuple(
        map(
            len,
            (
                d.CONTROL_COLUMNS,
                d.GAME_VENUE_COLUMNS,
                FIELDS,
                d.HOME_CONTEXT_COLUMNS,
                d.AWAY_CONTEXT_COLUMNS,
                d.ADDED_COLUMNS,
                d.TREATMENT_COLUMNS,
            ),
        )
    ) == (120, 2, 23, 23, 23, 48, 168)
    assert d.TREATMENT_COLUMNS[:120] == d.CONTROL_COLUMNS == tuple(d.MODEL_FEATURE_COLUMNS)
    assert len(set(d.TREATMENT_COLUMNS)) == 168
    assert not any(
        f"{side}_{f}" in d.ADDED_COLUMNS for side in ("home", "away") for f in DIAGNOSTIC_FIELDS
    )
    assert not any(
        "fingerprint" in f or "version" in f or f.endswith("_id") for f in d.ADDED_COLUMNS
    )


@pytest.mark.parametrize(
    "field",
    [
        "CONTROL_COLUMNS",
        "GAME_VENUE_COLUMNS",
        "HOME_CONTEXT_COLUMNS",
        "AWAY_CONTEXT_COLUMNS",
        "ADDED_COLUMNS",
        "TREATMENT_COLUMNS",
    ],
)
@pytest.mark.parametrize("mutation", ["truncate", "duplicate", "reverse"])
def test_contract_drift(monkeypatch, field, mutation):
    block = getattr(d, field)
    changed = (
        block[:-1]
        if mutation == "truncate"
        else ((block[0], *block[:-1]) if mutation == "duplicate" else block[::-1])
    )
    monkeypatch.setattr(d, field, changed)
    with pytest.raises(ValueError):
        d.validate_feature_contract()


def test_cohorts():
    p, s = d.requested_cohorts("all")
    assert p.name == "primary_strict" and p.seasons == tuple(range(2018, 2025))
    assert p.temporal_standard == "source-modification-time filtering over retained source records"
    assert "not blanket strict PIT" in p.temporal_limitations
    assert s.name == "sensitivity_2025_backfill" and s.seasons == tuple(range(2018, 2026))
    assert s.temporal_standard == "non_strict_week_aligned_sensitivity"
    assert d.requested_cohorts("primary") == (p,)
    assert d.requested_cohorts("sensitivity") == (s,)
    with pytest.raises(ValueError):
        d.requested_cohorts("invalid")


def test_statistical_constants_and_prediction_fields():
    assert d.BOOTSTRAP_RESAMPLES == 20_000
    assert d.BOOTSTRAP_SEED == 42
    assert d.BOOTSTRAP_CONFIDENCE_LEVEL == 0.95
    assert d.BOOTSTRAP_METHOD == "paired game-level percentile"
    assert d.PREDICTION_COLUMNS == (
        "game_id",
        "season",
        "kickoff_at",
        "home_team_id",
        "away_team_id",
        "actual_home_margin",
        "control_predicted_home_margin",
        "control_error",
        "control_absolute_error",
        "control_squared_error",
        "treatment_predicted_home_margin",
        "treatment_error",
        "treatment_absolute_error",
        "treatment_squared_error",
        "absolute_error_improvement",
        "squared_error_improvement",
    )
