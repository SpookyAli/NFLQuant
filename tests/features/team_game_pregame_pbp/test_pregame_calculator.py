"""Strict temporal isolation, weighted formulas, windows, and provenance."""

import hashlib
import json
from datetime import timedelta

import pytest

from nfl_quant.features.team_game_pbp.definitions import (
    TEAM_GAME_PBP_FEATURE_VERSION,
    normalize_seasons,
)
from nfl_quant.features.team_game_pregame_pbp.calculator import (
    aggregate_window,
    build_history_index,
    calculate_target_features,
    select_history_windows,
)
from nfl_quant.features.team_game_pregame_pbp.definitions import (
    FEATURE_FIELDS,
    ROLLING_METRICS,
    TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
    WINDOWS,
)


def test_pregame_seasons():
    assert normalize_seasons([2020, 2018, 2020, 2019]) == (2018, 2019, 2020)
    with pytest.raises(ValueError, match="At least one season"):
        normalize_seasons([])


@pytest.mark.parametrize("status", ["scheduled", "final"])
def test_targets_and_cold_starts(target_factory, status):
    rows = calculate_target_features(target_factory(game_status=status), {})
    assert len(rows) == 2
    assert [(r["team_id"], r["opponent_team_id"], r["is_home"]) for r in rows] == [
        (1, 2, True),
        (2, 1, False),
    ]
    for row in rows:
        assert set(row) == set(FEATURE_FIELDS)
        assert row["feature_version"] == TEAM_GAME_PREGAME_PBP_FEATURE_VERSION
        assert row["source_feature_version"] == TEAM_GAME_PBP_FEATURE_VERSION
        for count in (
            "history_games_prior",
            "season_games_prior",
            "l3_games",
            "l5_games",
            "season_games",
            "source_history_rows",
        ):
            assert row[count] == 0
        assert row["source_max_updated_at"] is None
        assert row["source_fingerprint"] == hashlib.sha256(b"[]").hexdigest()
        assert all(
            row[f"{window}_{metric}"] is None for window in WINDOWS for metric in ROLLING_METRICS
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"away_team_id": 1},
        {"home_team_id": None},
        {"away_team_id": None},
        {"kickoff_at": None},
        {"game_status": "in_progress"},
    ],
)
def test_invalid_target(target_factory, changes):
    with pytest.raises(ValueError, match="Invalid target"):
        calculate_target_features(target_factory(**changes), {})


def test_strict_cutoff_own_game_and_week_irrelevance(source_factory, target_factory):
    target = target_factory(week=1)
    kickoff = target["kickoff_at"]
    sources = [
        source_factory(1, kickoff_at=kickoff - timedelta(seconds=1), week=99),
        source_factory(2, kickoff_at=kickoff, week=0),
        source_factory(3, kickoff_at=kickoff + timedelta(seconds=1), week=0),
        source_factory(target["game_id"], kickoff_at=kickoff),
    ]
    index = build_history_index(sources)
    rows = calculate_target_features(target, index)
    assert rows[0]["history_games_prior"] == 1
    assert rows[0]["l5_games"] == 1
    assert rows[1]["history_games_prior"] == 0
    # Explicit ID exclusion also prevents leakage if input contains stale own-game metadata.
    sources[-1]["kickoff_at"] = kickoff - timedelta(days=1)
    assert calculate_target_features(target, build_history_index(sources)) == rows


def test_nonqualifying_source_games(source_factory, target_factory):
    sources = [
        source_factory(1, game_status="scheduled"),
        source_factory(2, feature_version="other"),
        source_factory(3, kickoff_at=None),
    ]
    assert (
        calculate_target_features(target_factory(), build_history_index(sources))[0][
            "history_games_prior"
        ]
        == 0
    )


def test_recent_windows_cross_seasons_and_ties(source_factory, target_factory):
    sources = [source_factory(i, season=2017 if i < 6 else 2018) for i in range(1, 8)]
    # Ties are ordered by game_id, and input order must not affect the result.
    sources[-1]["kickoff_at"] = sources[-2]["kickoff_at"]
    index = build_history_index(list(reversed(sources)))
    prior, windows = select_history_windows(target_factory(), 1, index)
    assert len(prior) == 7
    assert [r["game_id"] for r in windows["l3"]] == [5, 6, 7]
    assert [r["game_id"] for r in windows["l5"]] == [3, 4, 5, 6, 7]
    assert [r["game_id"] for r in windows["season"]] == [6, 7]
    row = calculate_target_features(target_factory(), index)[0]
    assert (row["history_games_prior"], row["season_games_prior"], row["season_games"]) == (7, 2, 2)
    assert row == calculate_target_features(target_factory(), build_history_index(sources))[0]


def test_short_history_and_new_season(source_factory, target_factory):
    sources = [source_factory(1, season=2017), source_factory(2, season=2017)]
    row = calculate_target_features(target_factory(), build_history_index(sources))[0]
    assert row["l3_games"] == row["l5_games"] == 2
    assert row["season_games"] == 0
    assert row["l3_offense_epa_per_play"] == 0.2
    assert row["season_offense_epa_per_play"] is None


def test_weighted_offense_and_defense(source_factory):
    first = source_factory(
        1,
        offense_plays=10,
        offense_epa_total=10,
        offense_successes=8,
        offense_explosive_plays=4,
        offense_dropbacks=9,
        offense_designed_rushes=1,
        neutral_dropbacks=4,
        neutral_designed_rushes=1,
        offense_drives=2,
        defense_plays=20,
        defense_epa_allowed_total=-10,
        defense_successes_allowed=4,
        defense_explosive_plays_allowed=2,
        defense_dropbacks_faced=4,
        defense_designed_rushes_faced=6,
        neutral_dropbacks_faced=1,
        neutral_designed_rushes_faced=4,
        defense_drives_faced=4,
    )
    second = source_factory(
        2,
        offense_plays=30,
        offense_epa_total=-6,
        offense_successes=12,
        offense_explosive_plays=2,
        offense_dropbacks=3,
        offense_designed_rushes=7,
        neutral_dropbacks=1,
        neutral_designed_rushes=9,
        offense_drives=3,
        defense_plays=10,
        defense_epa_allowed_total=4,
        defense_successes_allowed=5,
        defense_explosive_plays_allowed=1,
        defense_dropbacks_faced=5,
        defense_designed_rushes_faced=0,
        neutral_dropbacks_faced=3,
        neutral_designed_rushes_faced=2,
        defense_drives_faced=2,
    )
    values = aggregate_window([first, second])
    expected = {
        "offense_epa_per_play": 4 / 40,
        "offense_success_rate": 20 / 40,
        "offense_explosive_rate": 6 / 40,
        "offense_dropback_rate": 12 / 20,
        "neutral_dropback_rate": 5 / 15,
        "offense_plays_per_drive": 40 / 5,
        "offense_plays_per_game": 40 / 2,
        "offense_drives_per_game": 5 / 2,
        "defense_epa_allowed_per_play": -6 / 30,
        "defense_success_rate_allowed": 9 / 30,
        "defense_explosive_rate_allowed": 3 / 30,
        "defense_dropback_rate_faced": 9 / 15,
        "neutral_dropback_rate_faced": 4 / 10,
        "defense_plays_per_drive_allowed": 30 / 6,
        "defense_plays_per_game": 30 / 2,
        "defense_drives_faced_per_game": 6 / 2,
    }
    for metric, value in expected.items():
        assert values[metric] == pytest.approx(value)
    assert values["offense_epa_per_play"] != pytest.approx((10 / 10 - 6 / 30) / 2)
    assert values["offense_success_rate"] != pytest.approx((8 / 10 + 12 / 30) / 2)


def test_empty_and_zero_denominators(source_factory):
    assert all(value is None for value in aggregate_window([]).values())
    zero = source_factory(
        offense_plays=0, offense_epa_total=None, defense_plays=0, defense_epa_allowed_total=None
    )
    values = aggregate_window([zero])
    for metric, value in values.items():
        if metric.endswith("per_game"):
            assert value == 0
        else:
            assert value is None
    # Positive plays with zero drives still have a null plays-per-drive metric.
    assert aggregate_window([source_factory()])["offense_plays_per_drive"] is None


@pytest.mark.parametrize("field", ["offense_epa_total", "defense_epa_allowed_total"])
def test_inconsistent_epa_rejected(source_factory, field):
    with pytest.raises(ValueError, match="positive.*null"):
        aggregate_window([source_factory(**{field: None})])


@pytest.mark.parametrize(
    "changes",
    [
        {"offense_plays": -1},
        {"defense_plays": None},
        {"offense_successes": 11},
        {"defense_explosive_plays_allowed": 11},
        {"opponent_team_id": 1},
        {"offense_epa_total": float("nan")},
    ],
)
def test_inconsistent_source_rejected(source_factory, changes):
    with pytest.raises(ValueError, match="Source game"):
        build_history_index([source_factory(**changes)])


def test_unweighted_clock_mean(source_factory):
    first = source_factory(
        1,
        offense_plays=1,
        offense_avg_game_clock_seconds_between_plays=10,
        defense_avg_game_clock_seconds_between_plays_allowed=0,
    )
    second = source_factory(
        2,
        offense_plays=100,
        offense_avg_game_clock_seconds_between_plays=30,
        defense_avg_game_clock_seconds_between_plays_allowed=20,
    )
    values = aggregate_window([first, second, source_factory(3)])
    assert values["offense_avg_game_clock_seconds_between_plays"] == 20
    assert values["defense_avg_game_clock_seconds_between_plays_allowed"] == 10
    assert values["offense_avg_game_clock_seconds_between_plays"] != (10 + 100 * 30) / 101
    assert (
        aggregate_window([source_factory()])["offense_avg_game_clock_seconds_between_plays"] is None
    )


def test_provenance_union_not_all_history(source_factory, target_factory):
    sources = [source_factory(i, season=2017 if i < 3 else 2018) for i in range(1, 10)]
    row = calculate_target_features(target_factory(), build_history_index(sources))[0]
    # L5 IDs 5..9 overlap with SEASON IDs 3..9. Prior IDs 1,2 are not provenance.
    expected_sources = [[source["game_id"], source["source_fingerprint"]] for source in sources[2:]]
    expected = hashlib.sha256(
        json.dumps(expected_sources, separators=(",", ":")).encode()
    ).hexdigest()
    assert row["source_history_rows"] == 7
    assert row["source_fingerprint"] == expected
    assert row["source_max_updated_at"] == sources[-1]["updated_at"]
    sources[0]["source_fingerprint"] = "f" * 64
    assert calculate_target_features(target_factory(), build_history_index(sources))[0] == row
    sources[-1]["source_fingerprint"] = "e" * 64
    assert (
        calculate_target_features(target_factory(), build_history_index(sources))[0][
            "source_fingerprint"
        ]
        != expected
    )


def test_target_labels_and_future_values_cannot_affect_features(source_factory, target_factory):
    target = target_factory(game_status="final")
    prior = source_factory(1)
    own = source_factory(target["game_id"], kickoff_at=target["kickoff_at"])
    future = source_factory(101, kickoff_at=target["kickoff_at"] + timedelta(days=1))
    before = calculate_target_features(target, build_history_index([prior, own, future]))
    own.update(offense_epa_total=999999, source_fingerprint="f" * 64)
    future.update(defense_epa_allowed_total=-999999)
    target.update(home_score=100, away_score=0)
    assert calculate_target_features(target, build_history_index([prior, own, future])) == before


def test_duplicate_source_rejected(source_factory):
    with pytest.raises(ValueError, match="Duplicate source"):
        build_history_index([source_factory(), source_factory()])


def test_team_histories_are_independent(source_factory, target_factory):
    sources = [
        source_factory(1),
        source_factory(1, team_id=2, opponent_team_id=1, offense_epa_total=10),
    ]
    home, away = calculate_target_features(target_factory(), build_history_index(sources))
    assert home["history_games_prior"] == away["history_games_prior"] == 1
    assert home["l3_offense_epa_per_play"] == 0.2
    assert away["l3_offense_epa_per_play"] == 1.0


def test_provenance_timestamp_is_max_not_latest_game(source_factory, target_factory):
    sources = [source_factory(1), source_factory(2)]
    sources[0]["updated_at"] = sources[1]["updated_at"] + timedelta(days=1)
    row = calculate_target_features(target_factory(), build_history_index(sources))[0]
    assert row["source_max_updated_at"] == sources[0]["updated_at"]


@pytest.mark.parametrize(
    "plays, epa",
    [("offense_plays", "offense_epa_total"), ("defense_plays", "defense_epa_allowed_total")],
)
def test_zero_plays_with_nonnull_total_rejected(source_factory, plays, epa):
    with pytest.raises(ValueError, match="zero.*requires null"):
        aggregate_window([source_factory(**{plays: 0, epa: 1})])
