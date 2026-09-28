from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone

import numpy as np
import pytest

from nfl_quant.features.team_game_elo_context.builder import build_rows, expected_home_result
from nfl_quant.features.team_game_elo_context.definitions import FIELDS, KEY


def test_cold_start_grain_orientation(game):
    home, away = build_rows([game(week=None)], covered_seasons=[2018])
    assert tuple(home) == FIELDS
    assert home["team_id"] == away["opponent_team_id"] == 1
    assert away["team_id"] == home["opponent_team_id"] == 2
    assert home["is_home"] is True and away["is_home"] is False
    for row in (home, away):
        assert row["pregame_elo_rating"] == 1500.0
        assert row["games_prior"] == row["season_games_prior"] == 0
        assert row["week"] is None
    assert len({tuple(r[k] for k in KEY) for r in (home, away)}) == 2


def test_expectation():
    assert expected_home_result(1500, 1500, True) == 0.5
    assert expected_home_result(1500, 1500, False) == pytest.approx(
        1 / (1 + 10 ** (-65 / 400)), abs=1e-14
    )
    assert expected_home_result(1500, 1500, False) == pytest.approx(0.592, abs=0.001)
    assert expected_home_result(1400, 1600, True) == pytest.approx(
        1 / (1 + 10 ** (200 / 400)), abs=1e-14
    )


@pytest.mark.parametrize("score,expected", [((21, 7), 1510), ((7, 21), 1490), ((7, 7), 1500)])
@pytest.mark.parametrize("phase", ["regular", "postseason"])
def test_update_k_zero_sum_tie_postseason(game, score, expected, phase):
    rows = build_rows(
        [
            game(home_score=score[0], away_score=score[1], season_phase=phase),
            game(2, 7),
        ],
        covered_seasons=[2018],
    )
    assert rows[2]["pregame_elo_rating"] == expected
    assert rows[3]["pregame_elo_rating"] == 3000 - expected
    assert rows[2]["games_prior"] == rows[2]["season_games_prior"] == 1


def test_hfa_not_persisted_and_no_rounding(game):
    rows = build_rows([game(neutral_site=False), game(2, 7)], covered_seasons=[2018])
    delta = 20 * (1 - 1 / (1 + 10 ** (-65 / 400)))
    assert rows[2]["pregame_elo_rating"] == pytest.approx(1500 + delta, abs=1e-12)
    assert rows[3]["pregame_elo_rating"] == pytest.approx(1500 - delta, abs=1e-12)
    assert rows[2]["pregame_elo_rating"] != round(rows[2]["pregame_elo_rating"], 2)


def test_no_mov(game):
    a = build_rows([game(home_score=8), game(2, 7)], covered_seasons=[2018])
    b = build_rows([game(home_score=70), game(2, 7)], covered_seasons=[2018])
    assert [r["pregame_elo_rating"] for r in a] == [r["pregame_elo_rating"] for r in b]
    assert a[2]["source_fingerprint"] != b[2]["source_fingerprint"]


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
def test_excluded_games(game, changes):
    ignored = game(**changes)
    ignored.pop("home_score")
    assert build_rows([ignored, game(2, 7)], covered_seasons=[2018]) == build_rows(
        [game(2, 7)], covered_seasons=[2018]
    )


def test_same_kickoff_and_causal_mutation(game):
    games = [game(), game(2, home_team_id=3, away_team_id=4), game(3, 7)]
    before = build_rows(games, covered_seasons=[2018])
    changed = deepcopy(games)
    changed[0]["home_score"] = 0
    after = build_rows(changed, covered_seasons=[2018])
    assert before[:4] == after[:4]  # Own and simultaneous peer rows AND hashes.
    assert before[4]["pregame_elo_rating"] != after[4]["pregame_elo_rating"]
    assert before[4]["source_fingerprint"] != after[4]["source_fingerprint"]
    changed[2]["home_score"] = 0
    assert (
        build_rows(changed, covered_seasons=[2018]) == after
    )  # Last target result cannot affect any pregame row.


@pytest.mark.parametrize("gap,rating", [(1, 1507.5), (2, 1505.625), (3, 1504.21875)])
def test_annual_carryover_gaps_and_counts(game, gap, rating):
    later = dict(season=2018 + gap, kickoff_at=datetime(2018 + gap, 9, 1, tzinfo=UTC))
    rows = build_rows(
        [
            game(),
            game(2, **later),
            game(
                3,
                season=2018 + gap,
                kickoff_at=later["kickoff_at"] + timedelta(days=7),
                home_team_id=1,
                away_team_id=3,
            ),
        ],
        covered_seasons=range(2018, 2018 + gap + 1),
    )
    assert rows[2]["pregame_elo_rating"] == rating
    assert rows[2]["games_prior"] == 1 and rows[2]["season_games_prior"] == 0
    expectation = 1 / (1 + 10 ** ((3000 - 2 * rating) / 400))
    assert rows[4]["pregame_elo_rating"] == pytest.approx(rating + 20 * (1 - expectation))
    assert rows[4]["games_prior"] == 2 and rows[4]["season_games_prior"] == 1
    assert rows[5]["pregame_elo_rating"] == 1500
    assert rows[5]["games_prior"] == rows[5]["season_games_prior"] == 0


def test_inactive_team_regresses_at_global_transitions(game):
    rows = build_rows(
        [
            game(),
            game(
                2,
                season=2019,
                kickoff_at=datetime(2019, 9, 1, tzinfo=UTC),
                home_team_id=3,
                away_team_id=4,
            ),
            game(3, season=2020, kickoff_at=datetime(2020, 9, 1, tzinfo=UTC)),
        ],
        covered_seasons=[2018, 2019, 2020],
    )
    assert rows[4]["pregame_elo_rating"] == 1505.625
    assert rows[4]["games_prior"] == 1 and rows[4]["season_games_prior"] == 0


def test_replay_selection_determinism_and_input_unchanged(game):
    games = [game(), game(2, 7), game(3, season=2019, kickoff_at=datetime(2019, 9, 1, tzinfo=UTC))]
    saved = deepcopy(games)
    rows = build_rows(games, covered_seasons=[2018, 2019])
    assert (
        build_rows(list(reversed(games)), covered_seasons=[2018, 2019])
        == rows
        == build_rows(games, covered_seasons=[2018, 2019])
    )
    assert games == saved
    assert build_rows(games, seasons=[2019], covered_seasons=[2018, 2019]) == rows[4:]
    assert len(rows) == 6
    assert len({tuple(r[k] for k in KEY) for r in rows}) == 6
    assert build_rows([], covered_seasons=[2018, 2019]) == []
    assert build_rows(games, seasons=[], covered_seasons=[2018, 2019]) == []


@pytest.mark.parametrize(
    "field,value",
    [
        ("home_score", None),
        ("home_score", float("nan")),
        ("away_score", float("inf")),
        ("home_score", True),
        ("home_score", -1),
        ("home_score", 21.0),
        ("away_score", "7"),
        ("home_team_id", None),
        ("away_team_id", 1),
        ("game_id", True),
        ("season", 2017),
        ("season_phase", "unknown"),
        ("game_status", "unknown"),
        ("neutral_site", None),
        ("neutral_site", 1),
        ("kickoff_at", datetime(2018, 9, 1)),
        ("kickoff_at", None),
        ("week", -1),
    ],
)
def test_invalid_semantics(game, field, value):
    with pytest.raises(ValueError):
        build_rows([game(**{field: value})], covered_seasons=[2018])


def test_missing_fields_duplicate_and_wrong_start(game):
    for field in ("home_score", "away_score", "kickoff_at"):
        raw = game()
        del raw[field]
        with pytest.raises(ValueError):
            build_rows([raw], covered_seasons=[2018])
    with pytest.raises(ValueError, match="Duplicate"):
        build_rows([game(), game()], covered_seasons=[2018])
    with pytest.raises(TypeError, match="replay_start_season"):
        build_rows([game()], replay_start_season=2019, covered_seasons=[2018])


def test_overlaps_fail(game):
    with pytest.raises(ValueError, match="equal kickoff"):
        build_rows([game(), game(2, away_team_id=3)], covered_seasons=[2018, 2019])
    for day in (0, -1):
        with pytest.raises(ValueError, match="Overlapping"):
            build_rows([game(), game(2, day, season=2019)], covered_seasons=[2018, 2019])


def test_numpy_integers_and_utc_normalize(game):
    raw = game()
    normalized = dict(raw)
    for field in (
        "game_id",
        "season",
        "week",
        "home_team_id",
        "away_team_id",
        "home_score",
        "away_score",
    ):
        normalized[field] = np.int64(raw[field])
    normalized["kickoff_at"] = raw["kickoff_at"].astimezone(timezone(timedelta(hours=-6)))
    assert build_rows([normalized, game(2, 7)], covered_seasons=[2018]) == build_rows(
        [raw, game(2, 7)], covered_seasons=[2018]
    )


@pytest.mark.parametrize("rating", [True, float("nan"), float("inf"), "1500"])
def test_invalid_expectation_rating(rating):
    with pytest.raises(ValueError):
        expected_home_result(rating, 1500, True)


def test_opponent_history_transitively_changes_rating(game):
    history = [
        game(home_team_id=3, away_team_id=4),
        game(2, 7, home_team_id=1, away_team_id=3),
        game(3, 14),
    ]
    baseline = build_rows(history, covered_seasons=[2018])
    changed = [dict(g) for g in history]
    changed[0]["home_score"] = 0
    altered = build_rows(changed, covered_seasons=[2018])
    assert baseline[:2] == altered[:2]
    assert baseline[2]["pregame_elo_rating"] == altered[2]["pregame_elo_rating"] == 1500
    assert baseline[4]["pregame_elo_rating"] != altered[4]["pregame_elo_rating"]


def test_non_neutral_tie_adjusts_toward_away(game):
    rows = build_rows([game(home_score=7, neutral_site=False), game(2, 7)], covered_seasons=[2018])
    delta = 20 * (0.5 - 1 / (1 + 10 ** (-65 / 400)))
    assert rows[2]["pregame_elo_rating"] == pytest.approx(1500 + delta, abs=1e-12)
    assert rows[3]["pregame_elo_rating"] == pytest.approx(1500 - delta, abs=1e-12)


def test_postseason_to_next_regular_season(game):
    rows = build_rows(
        [
            game(season_phase="postseason", kickoff_at=datetime(2019, 1, 1, tzinfo=UTC)),
            game(2, season=2019, kickoff_at=datetime(2019, 9, 1, tzinfo=UTC)),
        ],
        covered_seasons=[2018, 2019],
    )
    assert rows[2]["pregame_elo_rating"] == 1507.5
    assert rows[2]["games_prior"] == 1
    assert rows[2]["season_games_prior"] == 0


def test_unseen_midseason_and_empty_initial_seasons(game):
    late = game(season=2020, kickoff_at=datetime(2020, 9, 1, tzinfo=UTC))
    rows = build_rows([late], covered_seasons=[2018, 2019, 2020])
    assert rows[0]["pregame_elo_rating"] == 1500
    assert rows[0]["games_prior"] == rows[0]["season_games_prior"] == 0
    rows = build_rows(
        [game(), game(2, 7, home_team_id=3, away_team_id=4)], covered_seasons=[2018, 2019, 2020]
    )
    assert rows[2]["pregame_elo_rating"] == 1500
    assert rows[2]["games_prior"] == rows[2]["season_games_prior"] == 0


@pytest.mark.parametrize("years", [[2019], [2020], [2019, 2020], list(range(2020, 2026))])
def test_omitted_coverage_rejected(game, years):
    games = [game(year, season=year, kickoff_at=datetime(year, 9, 1, tzinfo=UTC)) for year in years]
    with pytest.raises(TypeError, match="covered_seasons"):
        build_rows(games)


@pytest.mark.parametrize(
    "years,coverage",
    [
        ([2019], [2019]),
        ([2020], [2020]),
        ([2020], [2019, 2020]),
        ([2019, 2020], [2019, 2020]),
        (list(range(2020, 2026)), list(range(2020, 2026))),
        ([2020], [2018, 2020]),
        ([2020], [2018, 2019]),
        ([2018], []),
        ([2018, 2020], [2018, 2020]),
    ],
)
def test_incomplete_coverage_rejected(game, years, coverage):
    games = [game(year, season=year, kickoff_at=datetime(year, 9, 1, tzinfo=UTC)) for year in years]
    with pytest.raises(ValueError, match="Coverage"):
        build_rows(games, covered_seasons=coverage)


@pytest.mark.parametrize(
    "coverage",
    [
        [True],
        [2018.0],
        ["2018"],
        [2017, 2018],
        [2018, 2018],
    ],
)
def test_invalid_coverage_values(game, coverage):
    with pytest.raises(ValueError):
        build_rows([game()], covered_seasons=coverage)


@pytest.mark.parametrize(
    "year,coverage",
    [
        (2019, [2018, 2019]),
        (2020, [2018, 2019, 2020]),
    ],
)
def test_explicitly_verified_empty_earlier_seasons(game, year, coverage):
    rows = build_rows(
        [game(season=year, kickoff_at=datetime(year, 9, 1, tzinfo=UTC))],
        covered_seasons=coverage,
    )
    assert rows[0]["pregame_elo_rating"] == 1500
    assert rows[0]["games_prior"] == rows[0]["season_games_prior"] == 0


def test_verified_full_history_vs_verified_empty_history(game):
    first = game()
    later = game(2, season=2019, kickoff_at=datetime(2019, 9, 1, tzinfo=UTC))
    full = build_rows([first, later], covered_seasons=[2018, 2019], seasons=[2019])
    assert full[0]["pregame_elo_rating"] == 1507.5
    assert full[0]["games_prior"] == 1
    with pytest.raises(ValueError, match="Coverage"):
        build_rows([later], covered_seasons=[2019])
    empty = build_rows([later], covered_seasons=[2018, 2019])
    assert empty[0]["pregame_elo_rating"] == 1500
    assert empty[0]["games_prior"] == 0


def test_verified_empty_intervening_season_preserves_two_carryovers(game):
    games = [game(), game(2, season=2020, kickoff_at=datetime(2020, 9, 1, tzinfo=UTC))]
    with pytest.raises(ValueError, match="Coverage"):
        build_rows(games, covered_seasons=[2018, 2020])
    rows = build_rows(games, covered_seasons=[2018, 2019, 2020])
    assert rows[2]["pregame_elo_rating"] == 1505.625
    assert rows[2]["games_prior"] == 1
    assert rows[2]["season_games_prior"] == 0


def test_coverage_order_container_and_extra_verified_season_do_not_change_hash(game):
    games = [game(), game(2, 7)]
    expected = build_rows(games, covered_seasons=[2018])
    for coverage in ([2019, 2018], (2018,), {2018}, iter([2018]), [np.int64(2018)]):
        assert build_rows(games, covered_seasons=coverage) == expected


def test_coverage_required_for_excluded_games_and_requested_empty_seasons(game):
    excluded = game(season=2020, game_status="scheduled")
    with pytest.raises(ValueError, match="Coverage"):
        build_rows([excluded], covered_seasons=[2018])
    assert build_rows([excluded], covered_seasons=[2018, 2019, 2020]) == []
    with pytest.raises(ValueError, match="Coverage"):
        build_rows([], covered_seasons=[2018], seasons=[2019])
    assert build_rows([], covered_seasons=[2018, 2019], seasons=[2019]) == []
    assert build_rows([], covered_seasons=[]) == []
