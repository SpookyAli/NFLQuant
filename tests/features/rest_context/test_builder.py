"""Frozen rest thresholds, chronology, eligibility and semantic fingerprints."""

from copy import deepcopy
from datetime import timedelta, timezone

import pytest

from nfl_quant.features.team_game_rest_context.builder import build_rows
from nfl_quant.features.team_game_rest_context.definitions import PREDICTORS, VERSION


def home(rows, gid):
    return next(r for r in rows if r["game_id"] == gid and r["is_home"])


def test_frozen_contract():
    assert VERSION == "team_game_rest_context_v1"
    assert PREDICTORS == (
        "rest_hours_since_previous_kickoff",
        "short_rest_flag",
        "extended_rest_flag",
        "games_in_prior_14_days",
        "games_in_prior_21_days",
    )


def test_cold_start_ignores_preseason_and_previous_season(game_factory):
    games = [
        game_factory(1, -30, season=2023),
        game_factory(2, -7, season_phase="preseason"),
        game_factory(3),
    ]
    row = home(build_rows(games), 3)
    for field in ("previous_game_id", "previous_kickoff_at", *PREDICTORS[:3]):
        assert row[field] is None
    assert row["games_in_prior_14_days"] == row["games_in_prior_21_days"] == 0
    assert not any(r["game_id"] == 2 for r in build_rows(games))


def test_latest_prior_orientation_postseason_and_future(game_factory):
    games = [
        game_factory(1),
        game_factory(2, 7),
        game_factory(3, 14, season_phase="postseason", home_team_id=20, away_team_id=10),
        game_factory(4, 21, game_status="scheduled"),
    ]
    rows = build_rows(games[::-1])
    assert [r["game_id"] for r in rows] == [1, 1, 2, 2, 3, 3, 4, 4]
    row = home(rows, 3)
    assert row["previous_game_id"] == 2
    assert row["rest_hours_since_previous_kickoff"] == 168
    assert row["team_id"] == 20 and row["opponent_team_id"] == 10
    assert row["games_in_prior_14_days"] == 2
    assert row["source_fingerprint"] == home(build_rows(games[:3]), 3)["source_fingerprint"]


@pytest.mark.parametrize("status", ["scheduled", "in_progress", "postponed"])
def test_latest_nonfinal_never_skipped(status, game_factory):
    games = [game_factory(1), game_factory(2, 7, game_status=status), game_factory(3, 14)]
    with pytest.raises(ValueError, match="latest previous game.*not final"):
        build_rows(games)


def test_cancelled_prior_and_equal_cancelled_excluded(game_factory):
    games = [
        game_factory(1),
        game_factory(2, 5, game_status="cancelled"),
        game_factory(3, 7),
        game_factory(4, 7, game_status="cancelled"),
    ]
    rows = build_rows(games)
    assert len(rows) == 4
    assert home(rows, 3)["previous_game_id"] == 1
    assert home(rows, 3)["games_in_prior_21_days"] == 1


def test_only_final_games_count_even_if_older_nonfinal_exists(game_factory):
    # Nonfinal is not the latest predecessor of the target; it never enters counts.
    # Use postponed then final at same-team chronology: publication must reject the
    # intermediate final target rather than hide its invalid predecessor.
    with pytest.raises(ValueError, match="not final"):
        build_rows(
            [game_factory(1, -7, game_status="postponed"), game_factory(2), game_factory(3, 7)]
        )


@pytest.mark.parametrize("status", ["cancelled", "postponed", "in_progress"])
def test_excluded_target_statuses(status, game_factory):
    assert build_rows([game_factory(game_status=status)]) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"kickoff_at": None},
        {"home_team_id": None},
        {"away_team_id": None},
        {"away_team_id": 10},
        {"season_phase": "preseason"},
    ],
)
def test_ineligible_target_metadata(changes, game_factory):
    assert build_rows([game_factory(**changes)]) == []


@pytest.mark.parametrize(
    "hours,short,extended",
    [
        (155.999, True, False),
        (156, False, False),
        (168, False, False),
        (180, False, False),
        (180.001, False, True),
    ],
)
def test_exact_thresholds(hours, short, extended, game_factory):
    first = game_factory()
    second = game_factory(2, kickoff_at=first["kickoff_at"] + timedelta(hours=hours))
    row = home(build_rows([second, first]), 2)
    assert row["rest_hours_since_previous_kickoff"] == pytest.approx(hours)
    assert row["short_rest_flag"] is short and row["extended_rest_flag"] is extended


def test_exact_elapsed_seconds_not_calendar_days(game_factory):
    first = game_factory()
    second = game_factory(2, kickoff_at=first["kickoff_at"] + timedelta(days=7, seconds=23))
    assert (
        home(build_rows([first, second]), 2)["rest_hours_since_previous_kickoff"]
        == (7 * 86400 + 23) / 3600
    )


def test_rolling_lower_boundaries(game_factory):
    target = game_factory(5, 30)
    kickoff = target["kickoff_at"]
    games = [
        game_factory(1, kickoff_at=kickoff - timedelta(days=21, microseconds=1)),
        game_factory(2, kickoff_at=kickoff - timedelta(days=21)),
        game_factory(3, kickoff_at=kickoff - timedelta(days=14, microseconds=1)),
        game_factory(4, kickoff_at=kickoff - timedelta(days=14)),
        target,
        game_factory(6, 40),
    ]
    row = home(build_rows(games), 5)
    assert row["games_in_prior_14_days"] == 1
    assert row["games_in_prior_21_days"] == 3


def test_duplicate_and_equal_team_kickoff_fail(game_factory):
    with pytest.raises(ValueError, match="Duplicate canonical"):
        build_rows([game_factory(), game_factory()])
    with pytest.raises(ValueError, match="Equal kickoff"):
        build_rows([game_factory(), game_factory(2, away_team_id=30)])
    with pytest.raises(ValueError, match="timezone-aware"):
        build_rows([game_factory(kickoff_at=game_factory()["kickoff_at"].replace(tzinfo=None))])


def test_timezone_equivalence_and_clock_independence(game_factory):
    games = [game_factory(1), game_factory(2, 7)]
    before = build_rows(games)
    altered = deepcopy(games)
    for g in altered:
        g["kickoff_at"] = g["kickoff_at"].astimezone(timezone(timedelta(hours=-6)))
        g.update(created_at="irrelevant", updated_at="different", home_score=99, away_score=0)
    assert build_rows(altered[::-1]) == before


@pytest.mark.parametrize("changed_id", [1, 2, 3])
def test_fingerprint_tracks_window_previous_target(changed_id, game_factory):
    games = [game_factory(1), game_factory(2, 7), game_factory(3, 14)]
    before = home(build_rows(games), 3)
    games[changed_id - 1]["kickoff_at"] += timedelta(hours=1)
    after = home(build_rows(games), 3)
    assert before["source_fingerprint"] != after["source_fingerprint"]


def test_outside_window_nonprevious_source_does_not_change_fingerprint(game_factory):
    games = [game_factory(1), game_factory(2, 30), game_factory(3, 37)]
    before = home(build_rows(games), 3)
    games[0]["kickoff_at"] += timedelta(hours=1)
    assert home(build_rows(games), 3)["source_fingerprint"] == before["source_fingerprint"]
