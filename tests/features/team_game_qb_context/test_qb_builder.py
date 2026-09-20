"""QB1 source selection and strict-prior continuity edge cases."""

from datetime import UTC, datetime, timedelta

import pytest

from nfl_quant.features.team_game_qb_context.builder import build_context_rows
from nfl_quant.features.team_game_qb_context.definitions import PREDICTIVE_FEATURE_COLUMNS


def home(games, sources):
    return [r for r in build_context_rows(games, sources) if r["team_id"] == 1]


@pytest.mark.parametrize(
    "change",
    [
        {"formation": "Special Teams"},
        {"depth_team": "2"},
        {"week": 2},
        {"team_id": 2},
        {"depth_position": "WR"},
        {"player_id": None},
        {"game_type": "WC"},
    ],
)
def test_legacy_no_fallback(game_factory, source_factory, change):
    row = home([game_factory()], [source_factory(**change)])[0]
    assert row["qb1_resolution_status"] == "missing"
    assert row["qb1_player_id"] is None


@pytest.mark.parametrize(
    "players,status,count",
    [
        ([11], "resolved", 1),
        ([11, 11], "resolved", 1),
        ([11, 12], "ambiguous", 2),
        ([], "missing", 0),
    ],
)
def test_legacy_distinct_identity(game_factory, source_factory, players, status, count):
    row = home([game_factory()], [source_factory(player=p) for p in players])[0]
    assert row["qb1_resolution_status"] == status
    assert row["qb1_candidate_count"] == count


def test_snapshot_strict_latest_including_absence(game_factory, source_factory):
    game = game_factory(season=2025)
    kick = game["kickoff_at"]
    sources = [
        source_factory(season=2025, snapshot_at=kick - timedelta(days=2)),
        source_factory(season=2025, player=12, snapshot_at=kick - timedelta(days=1)),
        source_factory(season=2025, player=13, snapshot_at=kick),
        source_factory(season=2025, player=14, snapshot_at=kick + timedelta(days=1)),
    ]
    row = home([game], sources)[0]
    assert row["qb1_player_id"] == 12
    assert row["source_snapshot_at"] == kick - timedelta(days=1)
    sources[1]["pos_abb"] = "WR"
    row = home([game], sources)[0]
    assert row["qb1_resolution_status"] == "missing"
    assert row["source_snapshot_at"] == kick - timedelta(days=1)
    assert home([game], sources[2:])[0]["source_snapshot_at"] is None


@pytest.mark.parametrize(
    "players,status", [([11, 11], "resolved"), ([11, 12], "ambiguous"), ([None], "missing")]
)
def test_snapshot_candidate_identity(game_factory, source_factory, players, status):
    game = game_factory(season=2025, kickoff=datetime(2026, 1, 11, tzinfo=UTC))
    sources = [
        source_factory(season=2025, player=p, snapshot_at=datetime(2026, 1, 10, tzinfo=UTC))
        for p in players
    ]
    row = home([game], sources)[0]
    assert row["qb1_resolution_status"] == status
    assert row["source_partition_season"] == 2025
    assert row["source_snapshot_at"].year == 2026


def test_exact_six_feature_contract():
    assert PREDICTIVE_FEATURE_COLUMNS == (
        "qb1_changed_from_previous_game",
        "qb1_prior_team_games",
        "qb1_prior_season_games",
        "qb1_consecutive_team_games",
        "team_qb1_changes_season_prior",
        "qb1_season_share_prior",
    )


def test_continuity_counts_shares_unresolved_breaks(game_factory, source_factory):
    identities = [11, 11, None, 12, 11, 11]
    games = [game_factory(i, week=i) for i in range(1, 7)]
    rows = home(games, [source_factory(player=p, week=i) for i, p in enumerate(identities, 1)])
    assert [r["qb1_changed_from_previous_game"] for r in rows] == [None, 0, None, None, 1, 0]
    assert [r["qb1_prior_team_games"] for r in rows] == [0, 1, None, 0, 2, 3]
    assert [r["qb1_consecutive_team_games"] for r in rows] == [0, 1, None, 0, 0, 1]
    assert [r["team_qb1_changes_season_prior"] for r in rows] == [0, 0, 0, 0, 0, 1]
    assert [r["qb1_season_share_prior"] for r in rows] == [None, 1, None, 0, 2 / 3, 3 / 4]


def test_season_reset_cross_season_history_and_ties(game_factory, source_factory):
    games = [
        game_factory(1, season=2023),
        game_factory(2),
        game_factory(3),
        game_factory(4, week=2),
    ]
    sources = [source_factory(season=2023), source_factory(), source_factory(week=2)]
    rows = home(games, sources)
    assert rows[1]["qb1_changed_from_previous_game"] is None
    assert rows[1]["qb1_prior_team_games"] == 1
    assert rows[1]["qb1_prior_season_games"] == 0
    assert rows[1]["qb1_consecutive_team_games"] == 1
    assert rows[1]["source_history_rows"] == rows[2]["source_history_rows"] == 1
    assert rows[3]["qb1_prior_team_games"] == 3
    assert rows[3]["qb1_prior_season_games"] == 2


def test_future_games_and_incidental_clocks_do_not_change_semantics(game_factory, source_factory):
    games, sources = [game_factory()], [source_factory()]
    initial = home(games, sources)[0]
    later = home(games + [game_factory(2, week=2)], sources + [source_factory(12, week=2)])[0]
    assert initial == later
    sources[0]["observed_at"] += timedelta(days=1)
    revised = home(games, sources)[0]
    assert initial["source_fingerprint"] == revised["source_fingerprint"]
    assert initial["source_max_observed_at"] != revised["source_max_observed_at"]
    sources[0]["player_id"] = 12
    assert initial["source_fingerprint"] != home(games, sources)[0]["source_fingerprint"]


def test_duplicate_games_rejected(game_factory):
    with pytest.raises(ValueError, match="Duplicate"):
        build_context_rows([game_factory(), game_factory()], [])
