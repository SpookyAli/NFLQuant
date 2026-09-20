"""Independent scenarios for temporal selection, identity and exact aggregate semantics."""

from copy import deepcopy
from datetime import timedelta, timezone

import pytest

from nfl_quant.features.team_game_availability.builder import build_rows
from nfl_quant.features.team_game_availability.definitions import PREDICTORS
from nfl_quant.ingestion.nflverse.injury_contract import semantic_hash


def test_latest_eligible_and_postgame_revision(corpus):
    inputs = corpus(report="Questionable", modified=-10)
    inputs[1].extend(
        [corpus(report="Out", modified=-1)[1][0], corpus(report="Doubtful", modified=1)[1][0]]
    )
    players, teams = build_rows(*inputs)
    assert len(players) == 1 and players[0]["report_status"] == "out"
    assert players[0]["source_time_basis"] == "source_modified"
    assert teams[0]["source_rows"] == 3 and teams[0]["listed_player_count"] == 1
    assert teams[0]["report_out_count"] == 1
    assert teams[0]["report_doubtful_count"] == teams[0]["report_questionable_count"] == 0
    assert len(teams) == 2 and teams[1]["coverage_status"] == "missing_source"
    assert all(teams[1][k] is None for k in PREDICTORS)


@pytest.mark.parametrize("offset", [0, 1])
def test_equal_and_after_kickoff_excluded(offset, corpus):
    players, teams = build_rows(*corpus(modified=offset))
    assert not players
    assert teams[0]["coverage_status"] == "no_eligible_pregame_rows"
    assert all(teams[0][k] is None for k in PREDICTORS)


def test_one_all_postgame_player_does_not_erase_eligible_player(corpus):
    inputs = corpus()
    later = corpus(modified=1, gsis="00-0034270")
    inputs[1].extend(later[1])
    inputs[3].append(dict(later[3][0], player_id=200))
    inputs[4].add(200)
    players, teams = build_rows(*inputs)
    assert len(players) == 1 and teams[0]["listed_player_count"] == 1


def test_conflicting_latest_tie_fails(corpus):
    inputs = corpus()
    inputs[1].append(corpus(report="Questionable")[1][0])
    with pytest.raises(ValueError, match="Conflicting latest"):
        build_rows(*inputs)


@pytest.mark.parametrize("season", [2025, 2026])
def test_modern_postgame_default_reject_and_explicit_backfill(season, corpus):
    inputs = corpus(season, observed=1)
    with pytest.raises(ValueError, match="pre-kickoff observation"):
        build_rows(*inputs)
    players, teams = build_rows(*inputs, policy="week-aligned")
    assert (
        players[0]["source_time_basis"] == teams[0]["source_time_basis"] == "week_aligned_backfill"
    )
    assert teams[0]["source_max_time"] is None
    assert players[0]["source_modified_at"] is None


def test_modern_backfill_conflicting_versions_fail(corpus):
    inputs = corpus(2025)
    inputs[1].append(corpus(2025, report="Questionable", observed=1)[1][0])
    with pytest.raises(ValueError, match="Conflicting latest"):
        build_rows(*inputs, policy="week-aligned")


def test_prospective_observed_latest_pre_kickoff(corpus):
    inputs = corpus(2026, report="Questionable", observed=-3)
    inputs[1].extend(
        [
            corpus(2026, report="Out", observed=-1)[1][0],
            corpus(2026, report="Doubtful", observed=1)[1][0],
        ]
    )
    players, teams = build_rows(*inputs)
    assert players[0]["report_status"] == "out"
    assert teams[0]["source_time_basis"] == "observed_at"


def test_equal_observation_rejected(corpus):
    with pytest.raises(ValueError, match="pre-kickoff"):
        build_rows(*corpus(2026, observed=0))


def test_note_known_but_no_severity(corpus):
    players, teams = build_rows(*corpus(report="Note", practice="Note"))
    row = teams[0]
    assert len(PREDICTORS) == 9
    assert row["report_status_known_count"] == row["practice_status_known_count"] == 1
    assert row["report_note_count"] == row["practice_note_count"] == 1
    assert all(
        row[k] == 0
        for k in PREDICTORS
        if k
        not in {"listed_player_count", "report_status_known_count", "practice_status_known_count"}
    )
    assert players[0]["report_status"] == "note"


def test_whitespace_present_legitimate_zeros(corpus):
    players, teams = build_rows(*corpus(report="\n    ", practice=" "))
    assert players[0]["report_status"] is None
    assert teams[0]["coverage_status"] == "present"
    assert teams[0]["listed_player_count"] == 1
    assert all(teams[0][k] == 0 for k in PREDICTORS[1:])


def test_identity_no_name_fallback_and_conflict(corpus):
    inputs = corpus()
    inputs[3].clear()
    with pytest.raises(ValueError, match="Unmapped GSIS"):
        build_rows(*inputs)
    inputs = corpus()
    inputs[3].append(dict(inputs[3][0], player_id=200))
    with pytest.raises(ValueError, match="Conflicting GSIS"):
        build_rows(*inputs)


def test_game_round_and_mapping_dates(corpus):
    inputs = corpus()
    inputs[0][0].update(season_phase="postseason", round_code="WC")
    assert all(r["coverage_status"] == "missing_source" for r in build_rows(*inputs)[1])
    inputs[1][0]["game_type"] = "WC"
    inputs[1][0]["source_record_hash"] = semantic_hash(inputs[1][0])
    assert build_rows(*inputs)[1][0]["coverage_status"] == "present"
    inputs[2][0]["valid_to"] = inputs[0][0]["kickoff_at"].date().replace(day=14)
    with pytest.raises(ValueError, match="team mapping"):
        build_rows(*inputs)


def test_unknown_status_and_corrupt_hash_fail(corpus):
    with pytest.raises(ValueError, match="Unknown injury status"):
        build_rows(*corpus(report="healthy"))
    inputs = deepcopy(corpus())
    inputs[1][0]["source_record_hash"] = "bad"
    with pytest.raises(ValueError, match="fingerprint"):
        build_rows(*inputs)


def test_fingerprints_stable_across_database_timezones(corpus):
    inputs = corpus()
    players, teams = build_rows(*inputs)
    alternate = deepcopy(inputs)
    zone = timezone(timedelta(hours=-6))
    alternate[0][0]["kickoff_at"] = alternate[0][0]["kickoff_at"].astimezone(zone)
    for field in ("date_modified", "first_observed_at"):
        alternate[1][0][field] = alternate[1][0][field].astimezone(zone)
    other_players, other_teams = build_rows(*alternate)
    assert [r["source_fingerprint"] for r in players] == [
        r["source_fingerprint"] for r in other_players
    ]
    assert [r["source_fingerprint"] for r in teams] == [
        r["source_fingerprint"] for r in other_teams
    ]
