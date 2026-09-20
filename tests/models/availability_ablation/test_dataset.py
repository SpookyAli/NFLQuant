"""Frozen ordering, joins, explicit exclusions and source provenance."""

from copy import deepcopy
from datetime import timedelta

import numpy as np
import pytest

from nfl_quant.features.team_game_availability.definitions import PREDICTORS
from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.spread_home_margin_availability_ablation import dataset as d
from nfl_quant.models.spread_home_margin_availability_ablation.definitions import (
    AVAILABILITY_COLUMNS,
    COHORTS,
    CONTROL_COLUMNS,
    TREATMENT_COLUMNS,
)


def test_exact_contract_and_paired_values(source_rows):
    expected = (
        "listed_player_count",
        "report_status_known_count",
        "report_out_count",
        "report_doubtful_count",
        "report_questionable_count",
        "practice_status_known_count",
        "practice_dnp_count",
        "practice_limited_count",
        "practice_full_count",
    )
    assert tuple(PREDICTORS) == expected
    assert AVAILABILITY_COLUMNS == tuple(f"{s}_{f}" for s in ("home", "away") for f in expected)
    assert len(CONTROL_COLUMNS) == 120 and len(TREATMENT_COLUMNS) == 138
    assert CONTROL_COLUMNS == tuple(MODEL_FEATURE_COLUMNS) == TREATMENT_COLUMNS[:120]
    assert TREATMENT_COLUMNS[120:] == AVAILABILITY_COLUMNS
    assert not any("qb1" in f or "source" in f or "coverage" in f for f in AVAILABILITY_COLUMNS)
    matrix, availability = source_rows
    matrix[0][MODEL_FEATURE_COLUMNS[4]] = None
    matrix[0]["home_qb1_prior_team_games"] = 99  # ignored, never selected by feature_array
    rows, exclusions, _ = d.prepare_cohort(matrix[::-1], availability, COHORTS["primary"])
    control, treatment = d.paired_arrays(rows)
    assert not exclusions
    assert control.shape == (21, 120) and treatment.shape == (21, 138)
    np.testing.assert_array_equal(control, treatment[:, :120])
    assert np.isfinite(treatment[:, 120:]).all()
    np.testing.assert_array_equal(treatment[0, 120:], list(range(9)) * 2)
    assert [r["game_id"] for r in rows] == list(range(1, 22))


@pytest.mark.parametrize(
    "change",
    ["missing", "duplicate", "team", "opponent", "orientation", "kickoff", "version", "game_id"],
)
def test_join_integrity_failures(change, source_rows):
    matrix, availability = deepcopy(source_rows)
    if change == "missing":
        availability.pop(0)
    elif change == "duplicate":
        availability.append(dict(availability[0]))
    else:
        field, value = {
            "team": ("team_id", 99),
            "opponent": ("opponent_team_id", 99),
            "orientation": ("is_home", False),
            "kickoff": (
                "target_kickoff_at",
                availability[0]["target_kickoff_at"] + timedelta(seconds=1),
            ),
            "version": ("feature_version", "other"),
            "game_id": ("game_id", 999),
        }[change]
        availability[0][field] = value
    with pytest.raises(ValueError):
        d.prepare_cohort(matrix, availability, COHORTS["primary"])


@pytest.mark.parametrize(
    "state,basis",
    [("missing_source", "missing_source"), ("no_eligible_pregame_rows", "source_modified")],
)
def test_explicit_coverage_excludes_both_arms(state, basis, source_rows):
    matrix, availability = deepcopy(source_rows)
    for row in availability[:2]:
        row.update(coverage_status=state, source_time_basis=basis)
        row.update(dict.fromkeys(PREDICTORS))
    rows, exclusions, summary = d.prepare_cohort(matrix, availability, COHORTS["primary"])
    assert len(rows) == 20 and all(r["game_id"] != 1 for r in rows)
    control, treatment = d.paired_arrays(rows)
    assert len(control) == len(treatment) == 20
    assert len(exclusions) == 2 and {e["team_side"] for e in exclusions} == {"home", "away"}
    assert summary["excluded_games_by_season"]["2018"] == 1
    assert summary["excluded_games_by_season_reason"] == [
        {"season": 2018, "reason": state, "games": 1}
    ]


@pytest.mark.parametrize("basis", ["week_aligned_backfill", "observed_at"])
@pytest.mark.parametrize("cohort", ["primary", "sensitivity"])
def test_legacy_forbidden_time_basis_fails(basis, cohort, source_rows):
    matrix, availability = deepcopy(source_rows)
    availability[0]["source_time_basis"] = basis
    with pytest.raises(ValueError, match="Forbidden historical"):
        d.prepare_cohort(matrix, availability, COHORTS[cohort])


@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), "2", True])
def test_no_missing_or_invalid_availability_admitted(value, source_rows):
    matrix, availability = deepcopy(source_rows)
    availability[0]["listed_player_count"] = value
    rows, exclusions, _ = d.prepare_cohort(matrix, availability, COHORTS["primary"])
    assert len(rows) == 20
    assert "listed_player_count" in exclusions[0]["reason"]
    assert np.isfinite(d.paired_arrays(rows)[1][:, 120:]).all()
    rows[0]["home_listed_player_count"] = value
    with pytest.raises(ValueError, match="complete-case"):
        d.paired_arrays(rows)


def test_sensitivity_2025_requires_backfill(source_rows):
    matrix, availability = deepcopy(source_rows)
    rows, _, _ = d.prepare_cohort(matrix, availability, COHORTS["sensitivity"])
    assert len(rows) == 24
    assert COHORTS["sensitivity"].temporal_standard == "non_strict_week_aligned_sensitivity"
    availability[-1]["source_time_basis"] = "source_modified"
    with pytest.raises(ValueError, match="Forbidden historical"):
        d.prepare_cohort(matrix, availability, COHORTS["sensitivity"])


@pytest.mark.parametrize(
    "field",
    [
        "source_fingerprint",
        "home_availability_source_fingerprint",
        "away_availability_source_fingerprint",
        "target_home_margin",
    ],
)
def test_fingerprint_captures_all_sources_and_target(field, source_rows):
    rows, _, _ = d.prepare_cohort(*source_rows, COHORTS["primary"])
    before = d.experiment_fingerprint(rows)
    assert before == d.experiment_fingerprint(rows[::-1])
    rows[0][field] = 123.0 if field == "target_home_margin" else "changed"
    assert d.experiment_fingerprint(rows) != before
