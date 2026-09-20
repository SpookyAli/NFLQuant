"""Independent reconstruction catches bad chronology, arithmetic and persistence clocks."""

from datetime import timedelta

import pytest

from nfl_quant.features.team_game_rest_context import builder
from nfl_quant.features.team_game_rest_context.validation import validate_rows


def test_valid_report_and_no_builder_dependency(monkeypatch, game_factory):
    games = [game_factory(1), game_factory(2, 7)]
    rows = builder.build_rows(games)
    monkeypatch.setattr(builder, "build_rows", lambda *a: pytest.fail("Validator called builder"))
    report = validate_rows(games, rows)
    assert report["violations"] == []
    assert report["target_games"] == 2 and report["team_rows"] == 4
    assert report["cold_start_rows"] == report["rows_with_previous_game"] == 2
    assert report["rest_hours"] == {"min": 168, "median": 168, "max": 168}
    assert report["prior_14_distribution"] == {0: 2, 1: 2}
    assert report["temporal_violations"] == report["fingerprint_violations"] == 0
    assert not report["idempotence_baseline_checked"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("previous_game_id", 99),
        ("rest_hours_since_previous_kickoff", -1),
        ("short_rest_flag", True),
        ("extended_rest_flag", True),
        ("games_in_prior_14_days", 7),
        ("games_in_prior_21_days", 7),
        ("is_home", False),
        ("opponent_team_id", 77),
        ("source_fingerprint", "bad"),
        ("feature_version", "bad"),
        ("team_id", 999),
        ("season", 2023),
    ],
)
def test_corrupt_rows_fail(field, value, game_factory):
    games = [game_factory(1), game_factory(2, 7)]
    rows = builder.build_rows(games)
    rows[2][field] = value
    assert validate_rows(games, rows)["violations"]


def test_future_previous_and_wrong_target_kickoff(game_factory):
    games = [game_factory(1), game_factory(2, 7)]
    rows = builder.build_rows(games)
    rows[2]["previous_kickoff_at"] = games[1]["kickoff_at"]
    assert validate_rows(games, rows)["temporal_violations"] == 1
    rows = builder.build_rows(games)
    rows[2]["target_kickoff_at"] += timedelta(seconds=1)
    assert any("target_kickoff_at" in v for v in validate_rows(games, rows)["violations"])


def test_future_previous_identity_cannot_hide_behind_past_timestamp(game_factory):
    games = [game_factory(1), game_factory(2, 7), game_factory(3, 14)]
    rows = builder.build_rows(games)
    rows[2]["previous_game_id"] = 3
    assert validate_rows(games, rows)["temporal_violations"] == 1


def test_missing_duplicate_and_cold_start_semantics(game_factory):
    games = [game_factory()]
    rows = builder.build_rows(games)
    assert validate_rows(games, rows[:1])["violations"]
    assert validate_rows(games, rows + [rows[0]])["violations"]
    rows[0]["short_rest_flag"] = False
    rows[0]["games_in_prior_14_days"] = 1
    assert len(validate_rows(games, rows)["violations"]) >= 2


def test_validator_nonfinal_and_equal_source_integrity(game_factory):
    games = [game_factory(1), game_factory(2, 7)]
    rows = builder.build_rows(games)
    games[0]["game_status"] = "in_progress"
    assert validate_rows(games, rows)["temporal_violations"] > 0
    games[0]["kickoff_at"] = games[1]["kickoff_at"]
    assert validate_rows(games, rows)["temporal_violations"] > 0


def test_baseline_unchanged_rows_preserve_clocks(game_factory):
    games = [game_factory()]
    rows = builder.build_rows(games)
    for row in rows:
        row.update(created_at=games[0]["kickoff_at"], updated_at=games[0]["kickoff_at"])
    prior = validate_rows(games, rows)["snapshot"]
    report = validate_rows(games, rows, baseline=prior)
    assert report["idempotence_baseline_checked"] and not report["violations"]
    rows[0]["updated_at"] += timedelta(seconds=1)
    assert any(
        "persistence clocks changed" in v
        for v in validate_rows(games, rows, baseline=prior)["violations"]
    )
