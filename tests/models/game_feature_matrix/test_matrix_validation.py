"""Independent validator detects mispairing, predictor corruption, and label leakage."""

from copy import deepcopy

import pytest

from nfl_quant.models.game_feature_matrix.builder import build_matrix_row
from nfl_quant.models.game_feature_matrix.validation import validate_matrix


def test_valid_matrix_passes(matrix_source_factory):
    sources = [matrix_source_factory(), matrix_source_factory(20, status="scheduled")]
    rows = [build_matrix_row(**source) for source in sources]
    assert validate_matrix(sources, rows) == []


@pytest.mark.parametrize(
    "field, value",
    [
        ("home_l3_offense_epa_per_play", 999),
        ("away_l5_offense_success_rate", 999),
        ("home_season_defense_plays_per_game", 999),
        ("away_history_games_prior", 999),
        ("home_team_id", 99),
        ("away_team_id", 99),
        ("target_home_margin", 999),
        ("target_total_points", 999),
        ("source_feature_version", "other"),
        ("kickoff_at", None),
        ("source_max_updated_at", None),
        ("neutral_site", True),
        ("home_source_fingerprint", "f" * 64),
        ("away_source_fingerprint", "f" * 64),
        ("source_fingerprint", "f" * 64),
    ],
)
def test_matrix_corruption_detected(matrix_source_factory, field, value):
    source = matrix_source_factory()
    row = build_matrix_row(**source)
    row[field] = value
    assert any(field in v["violation"] for v in validate_matrix([source], [row]))


def test_scheduled_nonnull_label_rejected(matrix_source_factory):
    source = matrix_source_factory(status="scheduled")
    row = build_matrix_row(**source)
    row["target_home_margin"] = 0
    row["target_total_points"] = 0
    errors = validate_matrix([source], [row])
    assert any("target_home_margin" in v["violation"] for v in errors)
    assert any("target_total_points" in v["violation"] for v in errors)


def test_missing_extra_duplicate_matrix(matrix_source_factory):
    source = matrix_source_factory()
    row = build_matrix_row(**source)
    assert validate_matrix([source], [])[0]["violation"] == "missing matrix row"
    assert validate_matrix([], [row])[0]["violation"] == "unexpected matrix target"
    assert any("duplicate matrix" in v["violation"] for v in validate_matrix([source], [row, row]))


@pytest.mark.parametrize(
    "side, field, value",
    [
        ("home", "team_id", 99),
        ("away", "opponent_team_id", 99),
        ("home", "is_home", False),
        ("away", "target_kickoff_at", None),
        ("home", "source_feature_version", "other"),
    ],
)
def test_validator_checks_source_pair_independently(matrix_source_factory, side, field, value):
    source = matrix_source_factory()
    row = build_matrix_row(**source)
    source[side][field] = value
    assert any(field in v["violation"] for v in validate_matrix([source], [row]))


def test_missing_source_and_result_detected(matrix_source_factory):
    source = matrix_source_factory()
    row = build_matrix_row(**source)
    for side in ("home", "away"):
        bad = deepcopy(source)
        bad[side] = None
        assert any(f"missing {side}" in v["violation"] for v in validate_matrix([bad], [row]))
    source["result"] = None
    assert any("final result" in v["violation"] for v in validate_matrix([source], [row]))
