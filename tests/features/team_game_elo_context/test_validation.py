"""Independent numeric fixtures and mutation tests; no production builder oracle."""

import ast
import inspect
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone

import pytest

from nfl_quant.features.team_game_elo_context import builder, fingerprint
from nfl_quant.features.team_game_elo_context import validation as v
from nfl_quant.ingestion.hashing import build_source_record_hash as sha

CONTRACT = {
    "feature_version": "team_game_elo_context_v1",
    "initial_rating": 1500.0,
    "elo_scale": 400.0,
    "k_factor": 20.0,
    "home_field_advantage": 65.0,
    "season_carryover": 0.75,
    "replay_start_season": 2018,
    "season_policy": "every_known_team_every_annual_transition",
    "kickoff_policy": "capture_entire_batch_before_updates",
}


def fixture_rows(games, states):
    """Encode hand-specified pregame (home, away, lifetime, season) values.

    This helper computes provenance only, not Elo or counts. Fixture games must
    already be chronologically ordered and eligible.
    """
    rows, history, year = [], sha(CONTRACT), 2018
    for index, (g, (home, away, lifetime, in_season)) in enumerate(zip(games, states, strict=True)):
        while year < g["season"]:
            year += 1
            history = sha({"prior": history, "entering_season": year})
        same_time_prior = [
            earlier for earlier in games[:index] if earlier["kickoff_at"] == g["kickoff_at"]
        ]
        # Same timestamp always uses the history captured before the first peer.
        if not same_time_prior:
            batch_history = history
        for is_home, rating in ((True, home), (False, away)):
            row = dict(
                game_id=g["game_id"],
                team_id=g["home_team_id"] if is_home else g["away_team_id"],
                opponent_team_id=g["away_team_id"] if is_home else g["home_team_id"],
                season=g["season"],
                season_phase=g["season_phase"],
                week=g["week"],
                target_kickoff_at=g["kickoff_at"],
                is_home=is_home,
                neutral_site=g["neutral_site"],
                feature_version="team_game_elo_context_v1",
                pregame_elo_rating=float(rating),
                games_prior=lifetime,
                season_games_prior=in_season,
            )
            row["source_fingerprint"] = sha(
                {
                    "contract": CONTRACT,
                    "prior_history": batch_history,
                    "row": dict(row),
                }
            )
            rows.append(row)
        history = sha({"prior": history, "game": dict(g)})
    return rows


def check(games, rows, coverage=(2018,), seasons=(2018,), **kwargs):
    return v.validate_rows(games, rows, covered_seasons=coverage, seasons=seasons, **kwargs)


@pytest.mark.parametrize(
    "scores,ratings",
    [
        ((21, 7), (1510, 1490)),
        ((7, 21), (1490, 1510)),
        ((7, 7), (1500, 1500)),
        ((70, 7), (1510, 1490)),
    ],
)
@pytest.mark.parametrize("phase", ["regular", "postseason"])
def test_hand_calculated_neutral_updates(game, scores, ratings, phase):
    games = [game(home_score=scores[0], away_score=scores[1], season_phase=phase), game(2, 7)]
    rows = fixture_rows(games, [(1500, 1500, 0, 0), (*ratings, 1, 1)])
    report = check(games, rows)
    assert report["violations"] == []
    assert report["eligible_games"] == 2 and report["cold_start_rows"] == 2
    assert report["rows_by_season"] == {"2018": 4}
    json.dumps(report, allow_nan=False)


@pytest.mark.parametrize("score,outcome", [(21, 1.0), (7, 0.5), (0, 0.0)])
def test_non_neutral_hfa_not_stored_zero_sum(game, score, outcome):
    change = 20 * (outcome - 1 / (1 + 10 ** (-65 / 400)))
    games = [game(home_score=score, neutral_site=False), game(2, 7)]
    rows = fixture_rows(games, [(1500, 1500, 0, 0), (1500 + change, 1500 - change, 1, 1)])
    assert rows[2]["pregame_elo_rating"] + rows[3]["pregame_elo_rating"] == 3000
    assert check(games, rows)["violations"] == []


@pytest.mark.parametrize("gap,rating", [(1, 1507.5), (2, 1505.625), (3, 1504.21875)])
def test_carryover_lifetime_and_season_counts(game, gap, rating):
    games = [game(), game(2, season=2018 + gap, kickoff_at=datetime(2018 + gap, 9, 1, tzinfo=UTC))]
    rows = fixture_rows(games, [(1500, 1500, 0, 0), (rating, 3000 - rating, 1, 0)])
    report = check(games, rows[2:], range(2018, 2019 + gap), (2018 + gap,))
    assert report["violations"] == []
    assert report["games_prior_max"] == 1 and report["season_games_prior_max"] == 0


def test_same_kickoff_and_temporal_fingerprints(game):
    games = [game(), game(2, home_team_id=3, away_team_id=4), game(3, 7)]
    rows = fixture_rows(games, [(1500, 1500, 0, 0), (1500, 1500, 0, 0), (1510, 1490, 1, 1)])
    assert check(list(reversed(games)), rows)["violations"] == []
    changed = deepcopy(games)
    changed[0]["home_score"] = 0
    assert check(changed[:2], rows[:4])["violations"] == []
    violations = check(changed, rows)["violations"]
    assert any("mismatch source_fingerprint" in x for x in violations)
    assert any("mismatch pregame_elo_rating" in x for x in violations)
    changed = deepcopy(games)
    changed[-1]["home_score"] = 0
    assert check(changed, rows)["violations"] == []


@pytest.mark.parametrize(
    "changes",
    [
        {"season_phase": "preseason"},
        {"game_status": "scheduled"},
        {"game_status": "in_progress"},
        {"game_status": "postponed"},
        {"game_status": "cancelled"},
    ],
)
def test_excluded_results_never_enter_history(game, changes):
    target = game(2, 7)
    rows = fixture_rows([target], [(1500, 1500, 0, 0)])
    assert check([game(**changes), target], rows)["violations"] == []


@pytest.mark.parametrize(
    "changes",
    [
        {"home_score": None},
        {"home_score": True},
        {"away_score": -1},
        {"home_score": 1.5},
        {"home_score": float("nan")},
        {"home_score": float("inf")},
        {"home_team_id": None},
        {"away_team_id": 1},
        {"kickoff_at": datetime(2018, 9, 1)},
        {"season_phase": "bad"},
        {"game_status": "bad"},
        {"season": True},
        {"neutral_site": 1},
    ],
)
def test_source_integrity(game, changes):
    assert check([game(**changes)], [])["violation_count"] > 0


def test_duplicate_game_team_and_overlapping_seasons(game):
    for games in (
        [game(), game()],
        [game(), game(2, away_team_id=3)],
        [game(), game(2, -1, season=2019)],
    ):
        assert check(games, [], (2018, 2019))["violation_count"] > 0


@pytest.mark.parametrize("coverage", [[], [2019], [2018, 2020], [True], [2018, 2018]])
def test_invalid_coverage(game, coverage):
    assert check([game(season=2020)], [], coverage, (2020,))["violation_count"] > 0


def test_verified_empty_and_requested_coverage(game):
    g = game(season=2019, kickoff_at=datetime(2019, 9, 1, tzinfo=UTC))
    rows = fixture_rows([g], [(1500, 1500, 0, 0)])
    assert check([g], rows, (2018, 2019), (2019,))["violations"] == []
    assert check([g], rows, (2019,), (2019,))["violation_count"] > 0
    assert check([], [], (2018,), (2019,))["violation_count"] > 0


@pytest.mark.parametrize(
    "field,value",
    [
        ("game_id", 99),
        ("team_id", 99),
        ("opponent_team_id", 99),
        ("season", 2019),
        ("season_phase", "postseason"),
        ("week", 2),
        ("is_home", False),
        ("neutral_site", False),
        ("feature_version", "bad"),
        ("pregame_elo_rating", 1501),
        ("pregame_elo_rating", float("nan")),
        ("games_prior", 1),
        ("games_prior", True),
        ("season_games_prior", 1),
        ("source_fingerprint", "bad"),
        ("target_kickoff_at", datetime(2018, 9, 1)),
    ],
)
def test_every_semantic_field_checked(game, field, value):
    g = game()
    rows = fixture_rows([g], [(1500, 1500, 0, 0)])
    rows[0][field] = value
    report = check([g], rows)
    assert report["violation_count"] > 0
    json.dumps(report, allow_nan=False)


def test_population_missing_extra_duplicate(game):
    g = game()
    rows = fixture_rows([g], [(1500, 1500, 0, 0)])
    for broken in (rows[:1], rows + [dict(rows[0], game_id=99)], rows + [rows[0]], [{}]):
        assert check([g], broken)["violation_count"] > 0


def test_clocks_and_baseline(game):
    games = [game()]
    rows = [
        dict(r, created_at="old", updated_at="old")
        for r in fixture_rows(games, [(1500, 1500, 0, 0)])
    ]
    baseline = v.persistence_snapshot(rows)
    assert check(games, rows, baseline=baseline)["persistence_clock_violations"] == 0
    rows[0]["updated_at"] = "new"
    assert check(games, rows)["violations"] == []
    report = check(games, rows, baseline=baseline)
    assert report["idempotence_baseline_checked"]
    assert report["persistence_clock_violations"] == 1
    baseline[(1, 1, "team_game_elo_context_v1")]["source_fingerprint"] = "old semantic version"
    assert check(games, rows, baseline=baseline)["violations"] == []
    candidate = fixture_rows(games, [(1500, 1500, 0, 0)])
    assert check(games, candidate)["violations"] == []


def test_utc_equivalence_and_source_clock_independence(game):
    g = game()
    rows = fixture_rows([g], [(1500, 1500, 0, 0)])
    for r in rows:
        r["target_kickoff_at"] = r["target_kickoff_at"].astimezone(timezone(timedelta(hours=-6)))
    assert check([dict(g, created_at="ignored", updated_at="ignored")], rows)["violations"] == []


def test_validator_independent_of_builder_and_fingerprint(monkeypatch, game):
    def forbidden(*args, **kwargs):
        raise AssertionError("production replay must not be used")

    for module, names in (
        (builder, ("build_rows", "expected_home_result")),
        (fingerprint, ("source_fingerprint", "extend_history", "initial_history_hash")),
    ):
        for name in names:
            monkeypatch.setattr(module, name, forbidden)
    tree = ast.parse(inspect.getsource(v))
    imports = [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert not any(name.endswith((".builder", ".fingerprint", ".publisher")) for name in imports)
    g = game()
    assert check([g], fixture_rows([g], [(1500, 1500, 0, 0)]))["violations"] == []
