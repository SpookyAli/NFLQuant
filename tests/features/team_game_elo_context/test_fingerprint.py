from datetime import timedelta, timezone

import pytest

from nfl_quant.features.team_game_elo_context.builder import build_rows
from nfl_quant.features.team_game_elo_context.fingerprint import (
    initial_history_hash,
    source_fingerprint,
    transition_fingerprint,
)


def test_clocks_and_extra_inputs_ignored(game):
    games = [game(), game(2, 7)]
    extra = [
        dict(
            g,
            created_at="x",
            updated_at="y",
            recorded_at="z",
            ingested_at="a",
            odds=123,
            available_at="b",
        )
        for g in games
    ]
    assert build_rows(games, covered_seasons=[2018]) == build_rows(extra, covered_seasons=[2018])


@pytest.mark.parametrize(
    "field,value",
    [
        ("game_id", 10),
        ("team_id", 10),
        ("opponent_team_id", 10),
        ("season", 2019),
        ("season_phase", "postseason"),
        ("week", None),
        ("is_home", False),
        ("neutral_site", False),
        ("feature_version", "other"),
        ("pregame_elo_rating", 1501),
        ("games_prior", 1),
        ("season_games_prior", 1),
    ],
)
def test_all_row_semantics_bound(game, field, value):
    row = build_rows([game()], covered_seasons=[2018])[0]
    history = initial_history_hash()
    assert source_fingerprint(dict(row, **{field: value}), history) != row["source_fingerprint"]


def test_kickoff_normalization_and_history_bound(game):
    row = build_rows([game()], covered_seasons=[2018])[0]
    history = initial_history_hash()
    shifted = dict(row, target_kickoff_at=row["target_kickoff_at"] + timedelta(seconds=1))
    assert source_fingerprint(shifted, history) != row["source_fingerprint"]
    equivalent = dict(
        row, target_kickoff_at=row["target_kickoff_at"].astimezone(timezone(timedelta(hours=5)))
    )
    assert source_fingerprint(equivalent, history) == row["source_fingerprint"]
    changed = source_fingerprint(row, transition_fingerprint(history, 2019))
    assert changed != row["source_fingerprint"]


@pytest.mark.parametrize(
    "change",
    [
        {"home_score": 70},
        {"neutral_site": False},
        {"week": 2},
        {"season_phase": "postseason"},
        {"game_status": "cancelled"},
    ],
)
def test_prior_provenance_corrections(game, change):
    prior = game(home_team_id=3, away_team_id=4)
    later = game(2, 7)
    original = build_rows([prior, later], covered_seasons=[2018])[-2:]
    corrected = build_rows([dict(prior, **change), later], covered_seasons=[2018])[-2:]
    assert original[0]["pregame_elo_rating"] == corrected[0]["pregame_elo_rating"] == 1500
    assert original[0]["source_fingerprint"] != corrected[0]["source_fingerprint"]
