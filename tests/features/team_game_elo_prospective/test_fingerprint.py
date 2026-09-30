"""Independent hash payloads and causal input mutation checks."""

from copy import deepcopy
from datetime import timedelta, timezone

import pytest

from nfl_quant.features.team_game_elo_prospective import fingerprint as f
from nfl_quant.ingestion.hashing import build_source_record_hash
from tests.features.team_game_elo_prospective.test_builder import final, run


def test_explicit_parameter_contract():
    expected = dict(
        feature_version="team_game_elo_prospective_v1",
        historical_elo_version="team_game_elo_context_v1",
        initial_rating=1500.0,
        elo_scale=400.0,
        k_factor=20.0,
        home_field_advantage=65.0,
        season_carryover=0.75,
        replay_start_season=2018,
        season_policy="canonical_season_order_with_strict_kickoff_compatibility",
        history_cutoff_policy="strict_prior_final_kickoff",
        scheduled_update_policy="never_update",
        same_kickoff_policy="combined_participant_integrity_then_capture_before_final_updates",
        annual_transition_policy="every_known_team_every_annual_transition",
    )
    assert f.parameter_contract() == expected
    assert f.initial_history_hash() == build_source_record_hash(expected)
    assert f.transition_fingerprint("prior", 2019) == build_source_record_hash(
        {"prior": "prior", "entering_season": 2019}
    )


def test_independent_target_payload(game):
    target = game()
    home = run([target])[0]
    payload = {
        "contract": f.parameter_contract(),
        "prior_history": f.initial_history_hash(),
        "target": target,
        "row": {
            "game_id": 1,
            "team_id": 1,
            "opponent_team_id": 2,
            "season": 2018,
            "season_phase": "regular",
            "week": 1,
            "target_kickoff_at": target["kickoff_at"],
            "is_home": True,
            "neutral_site": True,
            "feature_version": "team_game_elo_prospective_v1",
            "pregame_elo_rating": 1500.0,
            "games_prior": 0,
            "season_games_prior": 0,
        },
    }
    assert home["source_fingerprint"] == build_source_record_hash(payload)


def test_history_payload_and_rejection(game):
    history = final(game)
    assert f.extend_history("prior", history) == build_source_record_hash(
        {"prior": "prior", "game": history}
    )
    with pytest.raises(ValueError):
        f.extend_history("prior", game())


@pytest.mark.parametrize(
    "name,value",
    [
        ("VERSION", "other"),
        ("HISTORICAL_ELO_VERSION", "other"),
        ("INITIAL_RATING", 1400.0),
        ("K_FACTOR", 10.0),
        ("ELO_SCALE", 500.0),
        ("HOME_FIELD_ADVANTAGE", 70.0),
        ("SEASON_CARRYOVER", 0.5),
        ("REPLAY_START_SEASON", 2017),
    ],
)
def test_methodology_bound(game, monkeypatch, name, value):
    before = run([game()])[0]["source_fingerprint"]
    monkeypatch.setattr(f, name, value)
    assert run([game()])[0]["source_fingerprint"] != before


@pytest.mark.parametrize(
    "field,value",
    [
        ("game_id", 10),
        ("week", None),
        ("season_phase", "postseason"),
        ("home_team_id", 3),
        ("away_team_id", 4),
        ("neutral_site", False),
    ],
)
def test_target_metadata_bound(game, field, value):
    target = game()
    before = run([target])
    target[field] = value
    assert run([target])[0]["source_fingerprint"] != before[0]["source_fingerprint"]


def test_shuffle_timezone_scope_invariance(game):
    events = [final(game), game(2, 7), game(3, 14)]
    expected = run(events)
    changed = deepcopy(events[::-1])
    for row in changed:
        row["kickoff_at"] = row["kickoff_at"].astimezone(timezone(timedelta(hours=-6)))
    assert run(changed, covered_seasons={2018}, seasons=(2018,)) == expected
    assert run(events, covered_seasons=[2019, 2018], seasons=[2019, 2018]) == expected
    assert run(events) == expected


@pytest.mark.parametrize("field,value", [("home_score", 30), ("week", 2), ("neutral_site", False)])
def test_prior_corrections_bound(game, field, value):
    events = [final(game), game(2, 7)]
    before = run(events)
    events[0][field] = value
    assert run(events)[0]["source_fingerprint"] != before[0]["source_fingerprint"]


def test_future_and_scheduled_metadata_do_not_pollute_history(game):
    target = game(2, 7)
    future = final(game, 3, 14)
    events = [game(), target, future]
    expected = run(events)[2:]
    events[0].update(
        week=5, neutral_site=False, home_team_id=3, away_team_id=4, home_score="nonsense"
    )
    future["home_score"] = 0
    assert run(events)[2:] == expected


def test_clocks_and_extras_excluded(game):
    events = [final(game), game(2, 7)]
    expected = run(events)
    for row in events:
        row.update(
            created_at="today",
            updated_at="tomorrow",
            recorded_at="now",
            ingested_at="later",
            available_at="never",
            database_url="unused",
            persistence_id=123,
            market_spread=4.0,
        )
    assert run(events) == expected


def test_row_values_and_history_digest_bound(game):
    row = run([game()])[0]
    before = f.source_fingerprint(row, "history")
    assert f.source_fingerprint(row, "changed") != before
    for field, value in (
        ("pregame_elo_rating", 1500.1),
        ("games_prior", 1),
        ("season_games_prior", 1),
        ("is_home", False),
        ("feature_version", "other"),
        ("season", 2019),
        ("target_kickoff_at", row["target_kickoff_at"] + timedelta(seconds=1)),
    ):
        assert f.source_fingerprint({**row, field: value}, "history") != before
