"""Lossless matrix contracts, pairing, labels, and semantic provenance."""

from datetime import timedelta, timezone

import pytest

from nfl_quant.features.team_game_pregame_pbp.definitions import (
    TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
)
from nfl_quant.models.game_feature_matrix.builder import build_matrix_row
from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MATRIX_FIELDS,
    MODEL_FEATURE_COLUMNS,
    MODEL_METADATA_COLUMNS,
    MODEL_TARGET_COLUMNS,
    ROLLING_FIELDS,
    TEAM_FEATURE_FIELDS,
)


def test_model_contracts():
    assert GAME_MODEL_MATRIX_VERSION == "game_matrix_v1"
    assert len(MODEL_FEATURE_COLUMNS) == 120
    assert len(MODEL_METADATA_COLUMNS) == 17
    assert MODEL_TARGET_COLUMNS == ("target_home_margin", "target_total_points")
    contracts = [
        set(columns)
        for columns in (MODEL_FEATURE_COLUMNS, MODEL_TARGET_COLUMNS, MODEL_METADATA_COLUMNS)
    ]
    for columns in (MODEL_FEATURE_COLUMNS, MODEL_TARGET_COLUMNS, MODEL_METADATA_COLUMNS):
        assert len(columns) == len(set(columns))
    assert not contracts[0] & contracts[1]
    assert not contracts[0] & contracts[2]
    assert not contracts[1] & contracts[2]
    assert len(set(MATRIX_FIELDS)) == 136
    for column in MODEL_FEATURE_COLUMNS:
        assert not any(
            token in column
            for token in (
                "team_id",
                "game_id",
                "score",
                "target",
                "fingerprint",
                "updated_at",
                "kickoff",
                "spread",
                "total_line",
                "moneyline",
                "odds",
                "game_status",
            )
        )
    assert "season" not in MODEL_FEATURE_COLUMNS and "week" not in MODEL_FEATURE_COLUMNS


def test_all_features_copied_losslessly(matrix_source_factory):
    source = matrix_source_factory()
    row = build_matrix_row(**source)
    assert set(row) == set(MATRIX_FIELDS)
    assert row["source_feature_version"] == TEAM_GAME_PREGAME_PBP_FEATURE_VERSION
    for side in ("home", "away"):
        for field in TEAM_FEATURE_FIELDS:
            assert row[f"{side}_{field}"] == source[side][field]
    assert row["home_history_games_prior"] != row["away_history_games_prior"]
    assert row["home_l3_offense_epa_per_play"] is None
    assert row["source_max_updated_at"] == source["away"]["updated_at"]
    assert "home_score" not in row and "away_score" not in row


@pytest.mark.parametrize("side", ["home", "away"])
@pytest.mark.parametrize(
    "field, value",
    [
        ("game_id", 999),
        ("team_id", 999),
        ("opponent_team_id", 999),
        ("target_kickoff_at", None),
        ("feature_version", "other"),
    ],
)
def test_pair_mismatch_rejected(matrix_source_factory, side, field, value):
    source = matrix_source_factory()
    source[side][field] = value
    with pytest.raises(ValueError, match=f"{side} pregame {field}"):
        build_matrix_row(**source)


@pytest.mark.parametrize("side", ["home", "away"])
def test_missing_and_wrong_orientation(matrix_source_factory, side):
    source = matrix_source_factory()
    source[side]["is_home"] = not source[side]["is_home"]
    with pytest.raises(ValueError, match="is_home"):
        build_matrix_row(**source)
    source[side] = None
    with pytest.raises(ValueError, match=f"missing {side}"):
        build_matrix_row(**source)


def test_extra_pair_and_source_version_mismatch(matrix_source_factory):
    source = matrix_source_factory()
    source["pair_count"] = 3
    with pytest.raises(ValueError, match="exactly two"):
        build_matrix_row(**source)
    source["pair_count"] = 2
    source["home"]["source_feature_version"] = "other"
    with pytest.raises(ValueError, match="source_feature_version mismatch"):
        build_matrix_row(**source)


@pytest.mark.parametrize(
    "home_score, away_score, margin, total",
    [
        (24, 17, 7, 41),
        (10, 24, -14, 34),
        (20, 20, 0, 40),
        (0, 0, 0, 0),
    ],
)
def test_final_labels(matrix_source_factory, home_score, away_score, margin, total):
    source = matrix_source_factory()
    source["result"].update(home_score=home_score, away_score=away_score)
    row = build_matrix_row(**source)
    assert (row["target_home_margin"], row["target_total_points"]) == (margin, total)


def test_scheduled_ignores_result_and_final_requires_it(matrix_source_factory):
    source = matrix_source_factory(status="scheduled")
    row = build_matrix_row(**source)
    assert row["target_home_margin"] is row["target_total_points"] is None
    source["result"] = None
    assert build_matrix_row(**source) == row
    source["game"]["game_status"] = "final"
    with pytest.raises(ValueError, match="requires matching core.game_result"):
        build_matrix_row(**source)


@pytest.mark.parametrize("phase, expected", [("regular", False), ("postseason", True)])
def test_game_predictors(matrix_source_factory, phase, expected):
    source = matrix_source_factory()
    source["game"].update(season_phase=phase, neutral_site=True)
    row = build_matrix_row(**source)
    assert row["neutral_site"] is True
    assert row["is_postseason"] is expected


@pytest.mark.parametrize(
    "changes",
    [
        {"home_team_id": 2},
        {"away_team_id": None},
        {"kickoff_at": None},
        {"game_status": "in_progress"},
    ],
)
def test_invalid_game_rejected(matrix_source_factory, changes):
    source = matrix_source_factory()
    source["game"].update(changes)
    with pytest.raises(ValueError, match="invalid target"):
        build_matrix_row(**source)


def test_fingerprint_covers_actual_semantic_values(matrix_source_factory):
    source = matrix_source_factory()
    original = build_matrix_row(**source)["source_fingerprint"]
    assert build_matrix_row(**source)["source_fingerprint"] == original
    assert len(original) == 64 and original == original.lower()
    mutations = [
        ("home", "source_fingerprint", "f" * 64),
        ("away", "source_fingerprint", "e" * 64),
        ("home", ROLLING_FIELDS[0], 9.0),
        ("away", "history_games_prior", 100),
        ("game", "neutral_site", True),
        ("game", "week", 2),
        ("game", "season_phase", "postseason"),
        ("result", "home_score", 30),
    ]
    for section, field, value in mutations:
        changed = matrix_source_factory()
        changed[section][field] = value
        assert build_matrix_row(**changed)["source_fingerprint"] != original


def test_timestamps_not_fingerprinted(matrix_source_factory):
    source = matrix_source_factory()
    row = build_matrix_row(**source)
    source["game"]["updated_at"] = source["home"]["updated_at"] + timedelta(days=90)
    source["result"]["recorded_at"] = source["game"]["updated_at"]
    assert build_matrix_row(**source) == row
    source["home"]["updated_at"] += timedelta(days=10)
    changed = build_matrix_row(**source)
    assert changed["source_fingerprint"] == row["source_fingerprint"]
    assert changed["source_max_updated_at"] == source["home"]["updated_at"]


def test_kickoff_instant_is_canonicalized(matrix_source_factory):
    source = matrix_source_factory()
    original = build_matrix_row(**source)["source_fingerprint"]
    kickoff = source["game"]["kickoff_at"].astimezone(timezone(timedelta(hours=-5)))
    source["game"]["kickoff_at"] = kickoff
    source["home"]["target_kickoff_at"] = source["away"]["target_kickoff_at"] = kickoff
    assert build_matrix_row(**source)["source_fingerprint"] == original
    source["game"]["kickoff_at"] += timedelta(hours=1)
    source["home"]["target_kickoff_at"] = source["away"]["target_kickoff_at"] = source["game"][
        "kickoff_at"
    ]
    assert build_matrix_row(**source)["source_fingerprint"] != original


def test_cold_start_preserved(matrix_source_factory):
    source = matrix_source_factory(status="scheduled")
    for side in ("home", "away"):
        for field in TEAM_FEATURE_FIELDS:
            source[side][field] = None if field in ROLLING_FIELDS else 0
    row = build_matrix_row(**source)
    for side in ("home", "away"):
        assert all(row[f"{side}_{field}"] is None for field in ROLLING_FIELDS)
