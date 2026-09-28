"""Frozen preregistered contracts and fail-closed drift checks."""

import pytest

from nfl_quant.features.team_game_elo_context.definitions import VERSION
from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.spread_home_margin_elo_context_ablation import definitions as d


def test_exact_contract():
    d.validate_feature_contract()
    assert d.EXPERIMENT_VERSION == "spread_home_margin_elo_context_ablation_v1"
    assert d.ELO_CONTEXT_VERSION == VERSION == "team_game_elo_context_v1"
    assert d.CONTROL_COLUMNS == tuple(MODEL_FEATURE_COLUMNS)
    assert len(d.CONTROL_COLUMNS) == len(set(d.CONTROL_COLUMNS)) == 120
    assert d.ELO_CONTEXT_COLUMNS == ("home_pregame_elo_rating", "away_pregame_elo_rating")
    assert len(d.TREATMENT_COLUMNS) == len(set(d.TREATMENT_COLUMNS)) == 122
    assert d.TREATMENT_COLUMNS[:120] == d.CONTROL_COLUMNS
    assert d.TREATMENT_COLUMNS[120:] == d.ELO_CONTEXT_COLUMNS
    assert not {
        "home_minus_away_elo",
        "elo_difference",
        "expected_home_win_probability",
        "expected_away_win_probability",
        "games_prior",
        "season_games_prior",
    }.intersection(d.TREATMENT_COLUMNS)
    assert [c for c in d.TREATMENT_COLUMNS if "elo" in c.lower()] == list(d.ELO_CONTEXT_COLUMNS)
    assert d.COHORTS["primary"].name == "primary_canonical_chronology"
    assert d.COHORTS["primary"].seasons == tuple(range(2018, 2026))
    assert d.COHORTS["primary"].temporal_standard == (
        "current canonical game-order chronology; no historical source-revision reconstruction"
    )
    assert d.BOOTSTRAP_RESAMPLES == 20_000
    assert d.BOOTSTRAP_SEED == 42
    assert d.BOOTSTRAP_CONFIDENCE_LEVEL == 0.95
    assert d.BOOTSTRAP_METHOD == "paired game-level percentile"
    assert d.DEFAULT_OUTPUT_DIR.as_posix() == (
        "outputs/experiments/spread_home_margin_elo_context_ablation_v1"
    )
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


@pytest.mark.parametrize(
    "attribute,value",
    [
        ("CONTROL_COLUMNS", d.CONTROL_COLUMNS[:-1]),
        ("CONTROL_COLUMNS", d.CONTROL_COLUMNS[::-1]),
        ("CONTROL_COLUMNS", (d.CONTROL_COLUMNS[0],) * 120),
        ("ELO_CONTEXT_COLUMNS", d.ELO_CONTEXT_COLUMNS[::-1]),
        ("ELO_CONTEXT_COLUMNS", ("home_minus_away_elo", "away_pregame_elo_rating")),
        ("TREATMENT_COLUMNS", d.TREATMENT_COLUMNS[:-1]),
        ("TREATMENT_COLUMNS", d.TREATMENT_COLUMNS[::-1]),
        ("TREATMENT_COLUMNS", d.CONTROL_COLUMNS + (d.ELO_CONTEXT_COLUMNS[0],) * 2),
    ],
)
def test_contract_drift_rejected(monkeypatch, attribute, value):
    monkeypatch.setattr(d, attribute, value)
    with pytest.raises(ValueError):
        d.validate_feature_contract()
