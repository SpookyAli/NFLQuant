"""Validator finds corrupted rows without calling the production builder."""

from copy import deepcopy
from datetime import timedelta

import pytest

from nfl_quant.features.team_game_availability.builder import build_rows
from nfl_quant.features.team_game_availability.validation import validate_rows


@pytest.mark.parametrize(
    "season,policy,offset",
    [
        (2018, "reject", -2),
        (2024, "reject", -2),
        (2024, "reject", 0),
        (2025, "week-aligned", -2),
        (2026, "reject", -2),
    ],
)
def test_valid_populations(season, policy, offset, corpus):
    inputs = corpus(season, modified=offset)
    players, teams = build_rows(*inputs, policy=policy)
    report = validate_rows(*inputs, players, teams, policy=policy)
    assert report["violations"] == []
    assert report["expected_team_game_rows"] == report["stored_rows"] == 2
    assert report["source_missing_slices"] == 1
    assert report["player_identity_resolution"]["unmapped"] == 0


@pytest.mark.parametrize(
    "target,field,value,violation",
    [
        ("team", "report_out_count", -1, "arithmetic"),
        ("team", "report_status_known_count", 99, "arithmetic"),
        ("team", "report_note_count", 5, "report notes"),
        ("team", "practice_note_count", 5, "practice notes"),
        ("team", "coverage_status", "missing_source", "coverage"),
        ("team", "source_time_basis", "week_aligned_backfill", "time basis"),
        ("team", "source_fingerprint", "bad", "team fingerprint"),
        ("team", "opponent_team_id", 99, "orientation"),
        ("player", "source_fingerprint", "bad", "player fingerprint"),
        ("player", "source_record_hash", "bad", "provenance"),
        ("player", "player_id", 999, "GSIS integrity"),
        ("player", "source_time_basis", "week_aligned_backfill", "time basis"),
        ("player", "report_status", "questionable", "canonical report_status"),
        ("player", "canonical_position", "QB", "canonical position"),
    ],
)
def test_corruption_detected(target, field, value, violation, corpus):
    inputs = corpus()
    players, teams = build_rows(*inputs)
    (players if target == "player" else teams)[0][field] = value
    report = validate_rows(*inputs, players, teams)
    assert any(violation in v for v in report["violations"])


def test_missing_counts_cannot_be_zero(corpus):
    inputs = corpus()
    players, teams = build_rows(*inputs)
    teams[1]["listed_player_count"] = 0
    assert any("count/null" in v for v in validate_rows(*inputs, players, teams)["violations"])


def test_latest_eligible_population_rechecked(corpus):
    inputs = corpus()
    players, teams = build_rows(*inputs)
    inputs[1].append(corpus(report="Questionable", modified=-1)[1][0])
    assert any("provenance" in v for v in validate_rows(*inputs, players, teams)["violations"])


def test_timing_and_modern_policy_rechecked(corpus):
    inputs = corpus(2025, observed=1)
    players, teams = build_rows(*inputs, policy="week-aligned")
    assert any("not pre-kickoff" in v for v in validate_rows(*inputs, players, teams)["violations"])
    inputs = corpus()
    players, teams = build_rows(*inputs)
    players[0]["source_modified_at"] = inputs[0][0]["kickoff_at"]
    assert any(
        "source_modified_at" in v for v in validate_rows(*inputs, players, teams)["violations"]
    )


def test_population_and_uniqueness(corpus):
    inputs = corpus()
    players, teams = build_rows(*inputs)
    assert any("population" in v for v in validate_rows(*inputs, players, teams[:1])["violations"])
    assert "Duplicate player keys" in validate_rows(*inputs, players * 2, teams)["violations"]


def test_baseline_detects_noop_clock_mutation(corpus):
    inputs = corpus()
    players, teams = build_rows(*inputs)
    clock = inputs[0][0]["kickoff_at"]
    for row in players + teams:
        row.update(created_at=clock, updated_at=clock)
    baseline = validate_rows(*inputs, players, teams)["snapshot"]
    assert not validate_rows(*inputs, players, teams, baseline=baseline)["violations"]
    teams[0]["updated_at"] += timedelta(seconds=1)
    assert any(
        "unchanged row clocks" in v
        for v in validate_rows(*inputs, players, teams, baseline=baseline)["violations"]
    )
    altered = deepcopy(inputs)
    altered[1][0]["first_observed_at"] += timedelta(hours=1)
    assert any(
        "first observation changed" in v
        for v in validate_rows(*altered, players, teams, baseline=baseline)["violations"]
    )
