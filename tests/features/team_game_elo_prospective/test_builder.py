"""Replay causality, integrity, and equivalence using synthetic canonical mappings."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from math import isfinite

import numpy as np
import pytest

from nfl_quant.features.team_game_elo_context.builder import build_rows as historical_rows
from nfl_quant.features.team_game_elo_prospective import builder as b
from nfl_quant.features.team_game_elo_prospective.definitions import FIELDS, GAME_FIELDS, VERSION


def final(game, game_id=1, day=0, **overrides):
    return game(game_id, day, **dict(game_status="final", home_score=21, away_score=7, **overrides))


def run(games, **kwargs):
    return b.build_rows(games, covered_seasons=kwargs.pop("covered_seasons", [2018]), **kwargs)


def test_cold_grain_order_orientation(game):
    home, away = run([game(week=None)])
    assert home["team_id"] == away["opponent_team_id"] == 1
    assert away["team_id"] == home["opponent_team_id"] == 2
    assert home["is_home"] is True and away["is_home"] is False
    for row in (home, away):
        assert tuple(row) == FIELDS
        assert row["feature_version"] == VERSION
        assert row["pregame_elo_rating"] == 1500.0
        assert isfinite(row["pregame_elo_rating"])
        assert row["games_prior"] == row["season_games_prior"] == 0
        assert type(row["games_prior"]) is type(row["season_games_prior"]) is int
        assert row["week"] is None


@pytest.mark.parametrize(
    "scores,expected", [((21, 7), 1510.0), ((7, 21), 1490.0), ((7, 7), 1500.0)]
)
@pytest.mark.parametrize("phase", ["regular", "postseason"])
def test_final_update(game, scores, expected, phase):
    history = final(game, season_phase=phase)
    history.update(home_score=scores[0], away_score=scores[1])
    home, away = run([history, game(2, 7)])
    assert home["pregame_elo_rating"] == expected
    assert away["pregame_elo_rating"] == 3000 - expected
    assert home["games_prior"] == home["season_games_prior"] == 1


def test_hfa_target_neutral_and_no_rounding(game):
    history = final(game, neutral_site=False)
    target = game(2, 7, neutral_site=False)
    rows = run([history, target])
    expected = 1500 + 20 * (1 - 1 / (1 + 10 ** (-65 / 400)))
    assert rows[0]["pregame_elo_rating"] == expected
    assert expected != round(expected, 2)
    target["neutral_site"] = True
    changed = run([history, target])
    assert changed[0]["pregame_elo_rating"] == expected
    assert changed[0]["source_fingerprint"] != rows[0]["source_fingerprint"]


@pytest.mark.parametrize("value", [None, True, float("nan"), "bad", {}, 0, 100])
def test_scheduled_results_ignored(game, value):
    events = [final(game), game(2, 7)]
    expected = run(events)
    events[1].update(home_score=value, away_score=value)
    assert run(events) == expected


def test_no_scheduled_updates(game):
    events = [final(game), game(2, 7), game(3, 14)]
    rows = run(events)
    assert rows[0]["pregame_elo_rating"] == rows[2]["pregame_elo_rating"] == 1510
    assert rows[0]["games_prior"] == rows[2]["games_prior"] == 1
    assert rows[2:] == run([events[0], events[2]])
    events[1].update(game_status="final", home_score=7, away_score=21)
    changed = run(events)
    assert changed[0]["games_prior"] == 2
    assert changed[0]["pregame_elo_rating"] != rows[2]["pregame_elo_rating"]


@pytest.mark.parametrize("offset,count", [(-1, 1), (1, 0)])
def test_one_microsecond_cutoff(game, offset, count):
    target = game(2)
    history = final(game, kickoff_at=target["kickoff_at"] + timedelta(microseconds=offset))
    rows = run([target, history])
    assert rows[0]["games_prior"] == count
    assert rows[0]["pregame_elo_rating"] == (1510 if count else 1500)


def test_equal_time_disjoint_final_cannot_affect_target(game):
    target = game(2)
    history = final(game, home_team_id=3, away_team_id=4)
    assert run([history, target]) == run([target])
    history["home_score"] = 0
    assert run([history, target]) == run([target])


@pytest.mark.parametrize(
    "statuses",
    [
        ("scheduled", "scheduled"),
        ("final", "final"),
        ("final", "scheduled"),
        ("scheduled", "final"),
    ],
)
def test_combined_equal_kickoff_integrity(game, statuses, monkeypatch):
    events = [
        game(i + 1, game_status=status, home_score=21, away_score=7)
        for i, status in enumerate(statuses)
    ]

    def forbidden(*args):
        pytest.fail("Participant validation must precede target capture/final updates")

    monkeypatch.setattr(b, "source_fingerprint", forbidden)
    monkeypatch.setattr(b, "expected_home_result", forbidden)
    with pytest.raises(ValueError, match="equal kickoff"):
        run(events)


def test_disjoint_simultaneous_batches(game):
    events = [
        final(game),
        final(game, 2, home_team_id=3, away_team_id=4),
        game(4, 7, home_team_id=3, away_team_id=4),
        game(3, 7),
    ]
    rows = run(events[::-1])
    assert [r["game_id"] for r in rows] == [3, 3, 4, 4]
    assert [r["pregame_elo_rating"] for r in rows] == [1510, 1490, 1510, 1490]
    assert [r["games_prior"] for r in rows] == [1] * 4


@pytest.mark.parametrize("gap", [1, 2, 3])
def test_annual_transitions_and_repeated_targets(game, gap):
    year = 2018 + gap
    when = datetime(year, 9, 1, tzinfo=UTC)
    events = [
        final(game, season_phase="postseason"),
        game(2, season=year, kickoff_at=when),
        game(3, season=year, kickoff_at=when + timedelta(days=7)),
    ]
    rows = run(events, covered_seasons=range(2018, year + 1))
    for row in (rows[0], rows[2]):
        assert row["pregame_elo_rating"] == 1500 + 10 * 0.75**gap
        assert row["games_prior"] == 1
        assert row["season_games_prior"] == 0


def test_2026_to_2027_and_unseen_team(game):
    history = final(game, season=2026, kickoff_at=datetime(2026, 9, 1, tzinfo=UTC))
    target = game(2, season=2027, kickoff_at=datetime(2027, 9, 1, tzinfo=UTC), away_team_id=3)
    home, away = run([history, target], covered_seasons=range(2018, 2028))
    assert home["pregame_elo_rating"] == 1507.5
    assert home["games_prior"] == 1 and home["season_games_prior"] == 0
    assert away["pregame_elo_rating"] == 1500
    assert away["games_prior"] == away["season_games_prior"] == 0


def test_inactive_team_global_transition(game):
    history = [
        final(game),
        final(
            game,
            2,
            season=2019,
            kickoff_at=datetime(2019, 9, 1, tzinfo=UTC),
            home_team_id=3,
            away_team_id=4,
        ),
    ]
    target = game(3, season=2020, kickoff_at=datetime(2020, 9, 1, tzinfo=UTC))
    home, _ = run([*history, target], covered_seasons=range(2018, 2021))
    assert home["pregame_elo_rating"] == 1505.625
    assert home["games_prior"] == 1 and home["season_games_prior"] == 0


def test_historical_equivalence(game):
    history = [final(game, neutral_site=False), final(game, 2, 7, home_team_id=2, away_team_id=3)]
    target = game(
        3,
        season=2020,
        kickoff_at=datetime(2020, 9, 1, tzinfo=UTC),
        home_team_id=1,
        away_team_id=3,
        season_phase="postseason",
    )
    prospective = run([*history, target], covered_seasons=range(2018, 2021))
    finalized = {**target, "game_status": "final", "home_score": 0, "away_score": 7}
    historical = historical_rows([*history, finalized], covered_seasons=range(2018, 2021))[-2:]
    for left, right in zip(prospective, historical, strict=True):
        for key in (
            "team_id",
            "opponent_team_id",
            "pregame_elo_rating",
            "games_prior",
            "season_games_prior",
            "is_home",
        ):
            assert left[key] == right[key]
        assert left["feature_version"] != right["feature_version"]


@pytest.mark.parametrize(
    "changes",
    [
        {"season_phase": "preseason"},
        {"game_status": "in_progress"},
        {"game_status": "postponed"},
        {"game_status": "cancelled"},
        {"game_status": "final", "season_phase": "preseason"},
    ],
)
def test_excluded_events(game, changes):
    ignored = game(**changes, home_score="irrelevant", away_score=None)
    assert run([ignored, game(2, 7)]) == run([game(2, 7)])


@pytest.mark.parametrize("field", GAME_FIELDS)
def test_missing_metadata(game, field):
    row = game()
    del row[field]
    with pytest.raises(ValueError):
        run([row])


@pytest.mark.parametrize(
    "field,value",
    [
        ("game_id", 0),
        ("game_id", True),
        ("home_team_id", -1),
        ("away_team_id", "2"),
        ("away_team_id", 2.0),
        ("home_team_id", np.bool_(True)),
        ("away_team_id", 1),
        ("season", 2017),
        ("season", True),
        ("season", 2018.0),
        ("season", "2018"),
        ("week", -1),
        ("week", True),
        ("week", 1.0),
        ("kickoff_at", None),
        ("kickoff_at", datetime(2018, 9, 1)),
        ("neutral_site", None),
        ("neutral_site", 1),
        ("season_phase", "unknown"),
        ("game_status", "unknown"),
    ],
)
def test_invalid_metadata(game, field, value):
    with pytest.raises(ValueError):
        run([game(**{field: value})])


@pytest.mark.parametrize("field", ["home_score", "away_score"])
@pytest.mark.parametrize("value", [None, -1, True, 1.0, "1", float("nan"), float("inf")])
def test_invalid_final_results(game, field, value):
    row = final(game)
    row[field] = value
    with pytest.raises(ValueError):
        run([row])


def test_missing_final_score_nonmapping_duplicates(game):
    for rows in ([None], [game(), game()], [game(game_status="final")]):
        with pytest.raises(ValueError):
            run(rows)


@pytest.mark.parametrize(
    "coverage", [[], [2019], [2018, 2020], [2018, 2018], [True], [2018.0], ["2018"], [2017, 2018]]
)
def test_bad_coverage(game, coverage):
    with pytest.raises(ValueError):
        run([game()], covered_seasons=coverage)


def test_coverage_explicit_and_scope(game):
    with pytest.raises(TypeError):
        b.build_rows([game()])
    with pytest.raises(ValueError):
        run([], seasons=[2019])
    with pytest.raises(ValueError):
        run([game(season=2019, game_status="cancelled")])
    assert run([], covered_seasons=[2018, 2019], seasons=[2019]) == []
    target = game(2, season=2019, kickoff_at=datetime(2019, 9, 1, tzinfo=UTC))
    events = [final(game), target]
    expected = run(events, covered_seasons=[2018, 2019])
    assert run(events, covered_seasons={2019, 2018}, seasons=(2019,)) == expected
    assert run(events, covered_seasons=[2019, 2018], seasons=[2019, 2018]) == expected
    assert run(events, covered_seasons=[2018, 2019], seasons=[2018]) == []
    assert expected[0]["pregame_elo_rating"] == 1507.5


@pytest.mark.parametrize("offset", [0, -1])
def test_incompatible_season_chronology(game, offset):
    first = game()
    second = game(2, season=2019, kickoff_at=first["kickoff_at"] + timedelta(microseconds=offset))
    with pytest.raises(ValueError, match="chronology"):
        run([first, second], covered_seasons=[2018, 2019])


def test_input_immutability(game):
    events = [final(game), game(2, 7)]
    saved = deepcopy(events)
    run(events)
    assert events == saved
    events.append(game(3, 7))
    saved = deepcopy(events)
    with pytest.raises(ValueError):
        run(events)
    assert events == saved
