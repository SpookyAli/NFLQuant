"""Hand-specified prospective states, independent provenance, and mutation checks."""

import ast
import inspect
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone

import pytest

from nfl_quant.features.team_game_elo_context import builder as historical_builder
from nfl_quant.features.team_game_elo_context import fingerprint as historical_fingerprint
from nfl_quant.features.team_game_elo_prospective import builder, fingerprint
from nfl_quant.features.team_game_elo_prospective import validation as v
from nfl_quant.features.team_game_elo_prospective.definitions import GAME_FIELDS, SOURCE_FIELDS
from nfl_quant.ingestion.hashing import build_source_record_hash as sha

CONTRACT = {
    "feature_version": "team_game_elo_prospective_v1",
    "historical_elo_version": "team_game_elo_context_v1",
    "initial_rating": 1500.0,
    "elo_scale": 400.0,
    "k_factor": 20.0,
    "home_field_advantage": 65.0,
    "season_carryover": 0.75,
    "replay_start_season": 2018,
    "season_policy": "canonical_season_order_with_strict_kickoff_compatibility",
    "history_cutoff_policy": "strict_prior_final_kickoff",
    "scheduled_update_policy": "never_update",
    "same_kickoff_policy": "combined_participant_integrity_then_capture_before_final_updates",
    "annual_transition_policy": "every_known_team_every_annual_transition",
}


def fixture_rows(games, states):
    """Serialize hand-specified states; never calculate ratings or counts.

    Each scheduled game's state is (home rating, away rating, lifetime, season
    count), with counts optionally specified as a HOME/AWAY pair. Final entries
    use None. Input is already in canonical order.
    """
    rows, history, year, last_time = [], sha(CONTRACT), 2018, None
    for g, state in zip(games, states, strict=True):
        while year < g["season"]:
            year += 1
            history = sha({"prior": history, "entering_season": year})
        if g["kickoff_at"] != last_time:
            batch_history = history
        last_time = g["kickoff_at"]
        if g["game_status"] == "final":
            history = sha({"prior": history, "game": {f: g[f] for f in SOURCE_FIELDS}})
            continue
        home, away, lifetime, in_season = state
        for index, (is_home, rating) in enumerate(((True, home), (False, away))):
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
                feature_version=CONTRACT["feature_version"],
                pregame_elo_rating=float(rating),
                games_prior=lifetime[index] if isinstance(lifetime, tuple) else lifetime,
                season_games_prior=in_season[index] if isinstance(in_season, tuple) else in_season,
            )
            row["source_fingerprint"] = sha(
                {
                    "contract": CONTRACT,
                    "prior_history": batch_history,
                    "target": {f: g[f] for f in GAME_FIELDS},
                    "row": dict(row),
                }
            )
            rows.append(row)
    return rows


def check(games, rows, coverage=(2018,), seasons=(2018,), **kwargs):
    report = v.validate_rows(games, rows, covered_seasons=coverage, seasons=seasons, **kwargs)
    json.dumps(report, allow_nan=False)
    return report


def final(game, **changes):
    return game(game_status="final", home_score=21, away_score=7, **changes)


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
def test_neutral_hand_states(game, scores, ratings, phase):
    games = [
        game(game_status="final", home_score=scores[0], away_score=scores[1]),
        game(2, 7, season_phase=phase),
    ]
    rows = fixture_rows(games, [None, (*ratings, 1, 1)])
    report = check(games, rows)
    assert report["violations"] == []
    assert report["eligible_games"] == 1 and report["expected_team_rows"] == 2
    assert report["rows_by_season"] == {"2018": 2}
    assert report["cold_start_rows"] == 0


@pytest.mark.parametrize("score,outcome", [(21, 1.0), (7, 0.5), (0, 0.0)])
def test_independent_hfa(game, score, outcome):
    delta = 20 * (outcome - 1 / (1 + 10 ** (-65 / 400)))
    games = [
        game(game_status="final", home_score=score, away_score=7, neutral_site=False),
        game(2, 7),
    ]
    rows = fixture_rows(games, [None, (1500 + delta, 1500 - delta, 1, 1)])
    assert check(games, rows)["violations"] == []


@pytest.mark.parametrize("gap,rating", [(1, 1507.5), (2, 1505.625), (3, 1504.21875)])
def test_empty_seasons_inactive_team_and_unseen_team(game, gap, rating):
    games = [
        final(game),
        game(
            2, season=2018 + gap, kickoff_at=datetime(2018 + gap, 9, 1, tzinfo=UTC), away_team_id=3
        ),
    ]
    rows = fixture_rows(games, [None, (rating, 1500, (1, 0), 0)])
    report = check(games, rows, range(2018, 2019 + gap), (2018 + gap,))
    assert report["violations"] == []
    assert report["cold_start_rows"] == 1
    assert report["games_prior_max"] == 1 and report["season_games_prior_max"] == 0


def test_prior_equal_future_and_microsecond_cutoff(game):
    target = game(2, 1)
    prior = final(game, kickoff_at=target["kickoff_at"] - timedelta(microseconds=1))
    equal = final(game, game_id=3, kickoff_at=target["kickoff_at"], home_team_id=3, away_team_id=4)
    future = final(game, game_id=4, day=2)
    rows = fixture_rows([prior, target], [None, (1510, 1490, 1, 1)])
    assert check([future, equal, target, prior], list(reversed(rows)))["violations"] == []
    assert check([dict(prior, home_score=0), target], rows)["violation_count"] > 0
    assert (
        check([prior, target, dict(equal, home_score=0), dict(future, home_score=0)], rows)[
            "violations"
        ]
        == []
    )


def test_equal_time_final_before_target_id_never_enters_hash(game):
    games = [final(game, home_team_id=3, away_team_id=4), game(2)]
    rows = fixture_rows(games, [None, (1500, 1500, 0, 0)])
    assert check(games, rows)["violations"] == []


def test_scheduled_results_and_peers_never_update(game):
    games = [
        game(home_score="bad", away_score=float("nan")),
        game(2, home_team_id=3, away_team_id=4),
        game(3, 7),
    ]
    rows = fixture_rows(games, [(1500, 1500, 0, 0)] * 3)
    assert check(games, rows)["violations"] == []
    assert check([games[2]], rows[-2:])["violations"] == []


@pytest.mark.parametrize(
    "changes",
    [
        {"season_phase": "preseason"},
        {"game_status": "in_progress"},
        {"game_status": "postponed"},
        {"game_status": "cancelled"},
    ],
)
def test_excluded_history(game, changes):
    target = game(2, 7)
    rows = fixture_rows([target], [(1500, 1500, 0, 0)])
    assert check([dict(final(game), **changes), target], rows)["violations"] == []


@pytest.mark.parametrize(
    "changes",
    [
        {"home_score": None},
        {"home_score": True},
        {"away_score": -1},
        {"home_score": 1.5},
        {"home_score": float("nan")},
        {"home_team_id": None},
        {"home_team_id": True},
        {"game_id": 0},
        {"away_team_id": 1},
        {"kickoff_at": datetime(2018, 9, 1)},
        {"kickoff_at": None},
        {"season_phase": "bad"},
        {"game_status": "bad"},
        {"season": True},
        {"season": 2017},
        {"week": -1},
        {"week": True},
        {"neutral_site": 1},
    ],
)
def test_source_integrity(game, changes):
    assert check([dict(final(game), **changes)], [])["violation_count"] > 0


def test_missing_fields_nonmapping_duplicates_and_chronology(game):
    missing = game()
    del missing["week"]
    for games in ([missing], [None], [game(), game()], [game(), game(2, -1, season=2019)]):
        assert check(games, [], (2018, 2019))["violation_count"] > 0


@pytest.mark.parametrize(
    "statuses", [("scheduled", "scheduled"), ("final", "final"), ("final", "scheduled")]
)
def test_combined_same_kickoff_integrity(game, statuses):
    games = [
        game(i + 1, game_status=status, home_score=7, away_score=0)
        for i, status in enumerate(statuses)
    ]
    assert any("duplicate team" in s for s in check(games, [])["violations"])


@pytest.mark.parametrize(
    "coverage", [None, [], [2019], [2018, 2020], [True], [2018.0], ["2018"], [2018, 2018]]
)
def test_bad_coverage(game, coverage):
    assert check([game()], [], coverage)["violation_count"] > 0


def test_empty_coverage_and_requested_scope(game):
    assert check([], [], (2018, 2019), (2019,))["violations"] == []
    assert check([], [], (2018,), (2019,))["violation_count"] > 0
    g = game(season=2019, kickoff_at=datetime(2019, 9, 1, tzinfo=UTC))
    rows = fixture_rows([g], [(1500, 1500, 0, 0)])
    assert check([g], rows, (2018, 2019), (2019,))["violations"] == []
    assert check([g], [], (2018,), (2018,))["violation_count"] > 0
    assert check([g], [], (2018, 2019), (2018,))["violations"] == []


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
        ("pregame_elo_rating", float("inf")),
        ("games_prior", 1),
        ("games_prior", True),
        ("season_games_prior", 1),
        ("source_fingerprint", "bad"),
        ("target_kickoff_at", datetime(2018, 9, 2, tzinfo=UTC)),
        ("team_id", True),
        ("is_home", 1),
        ("week", -1),
    ],
)
def test_row_mutations(game, field, value):
    g = game()
    rows = fixture_rows([g], [(1500, 1500, 0, 0)])
    rows[0][field] = value
    assert check([g], rows)["violation_count"] > 0


def test_population_mutations(game):
    g = game()
    rows = fixture_rows([g], [(1500, 1500, 0, 0)])
    for broken in (rows[:1], rows + [dict(rows[0], game_id=99)], rows + [rows[0]], [{}], [None]):
        assert check([g], broken)["violation_count"] > 0


@pytest.mark.parametrize("clock", ["created_at", "updated_at"])
def test_clocks_and_snapshot(game, clock):
    g = game()
    rows = [
        dict(r, created_at="old", updated_at="old") for r in fixture_rows([g], [(1500, 1500, 0, 0)])
    ]
    baseline = v.persistence_snapshot(rows)
    with pytest.raises(ValueError, match="duplicate"):
        v.persistence_snapshot(rows + rows[:1])
    with pytest.raises(KeyError):
        v.persistence_snapshot(fixture_rows([g], [(1500, 1500, 0, 0)]))
    assert check([g], rows, baseline=baseline)["violations"] == []
    rows[0][clock] = "new"
    assert check([g], rows)["violations"] == []
    assert check([g], rows, baseline=baseline)["persistence_clock_violations"] == 1
    del rows[0][clock]
    assert check([g], rows, baseline=baseline)["persistence_clock_violations"] == 1
    baseline[(1, 1, CONTRACT["feature_version"])]["source_fingerprint"] = "different"
    assert check([g], rows, baseline=baseline)["violations"] == []


def test_utc_and_input_immutability(game):
    g = game()
    rows = fixture_rows([g], [(1500, 1500, 0, 0)])
    shifted = dict(g, kickoff_at=g["kickoff_at"].astimezone(timezone(timedelta(hours=-6))))
    before = deepcopy(rows)
    assert check([shifted], rows)["violations"] == []
    assert rows == before


def test_independence(monkeypatch, game):
    def forbidden(*args, **kwargs):
        raise AssertionError("production replay must not be used")

    for module, names in (
        (builder, ("build_rows", "expected_home_result")),
        (
            fingerprint,
            (
                "parameter_contract",
                "initial_history_hash",
                "transition_fingerprint",
                "extend_history",
                "source_fingerprint",
            ),
        ),
        (historical_builder, ("build_rows", "expected_home_result")),
        (historical_fingerprint, ("source_fingerprint", "extend_history", "initial_history_hash")),
    ):
        for name in names:
            monkeypatch.setattr(module, name, forbidden)
    for node in ast.walk(ast.parse(inspect.getsource(v))):
        if isinstance(node, ast.ImportFrom):
            assert not any(
                x in (node.module or "") for x in ("builder", "fingerprint", "publisher")
            )
            assert not any(a.name in ("builder", "fingerprint", "publisher") for a in node.names)
        elif isinstance(node, ast.Import):
            assert not any(
                x in a.name for a in node.names for x in ("builder", "fingerprint", "publisher")
            )
    games = [final(game), game(2, 7)]
    assert check(games, fixture_rows(games, [None, (1510, 1490, 1, 1)]))["violations"] == []


def test_second_final_positive_exponent_and_transitive_history(game):
    # First away win puts home below away; second neutral game exercises the
    # positive-exponent branch without borrowing production Elo calculations.
    first = game(game_status="final", home_score=0, away_score=7)
    second = game(2, 1, game_status="final", home_score=21, away_score=7)
    target = game(3, 2)
    power = 10 ** (-20 / 400)
    delta = 20 * (1 - power / (1 + power))
    games = [first, second, target]
    rows = fixture_rows(games, [None, None, (1490 + delta, 1510 - delta, 2, 2)])
    assert check(games, rows)["violations"] == []


def test_same_timestamp_final_batch_then_later_targets(game):
    games = [
        final(game),
        final(game, game_id=2, home_team_id=3, away_team_id=4),
        game(3, 1, home_team_id=1, away_team_id=3),
    ]
    rows = fixture_rows(games, [None, None, (1510, 1510, 1, 1)])
    assert check(list(reversed(games)), rows)["violations"] == []
