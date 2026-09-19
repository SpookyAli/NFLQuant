"""Feature definitions, perspectives, and complete-game provenance."""

import hashlib
import json

import pytest

from nfl_quant.features.team_game_pbp.calculator import (
    average_clock_interval,
    calculate_game_features,
    calculate_metrics,
    is_eligible_play,
    is_explosive,
    is_neutral,
)
from nfl_quant.features.team_game_pbp.definitions import (
    FEATURE_FIELDS,
    METRIC_COLUMNS,
    TEAM_GAME_PBP_FEATURE_VERSION,
    normalize_seasons,
)


def test_feature_seasons():
    assert normalize_seasons([2020, 2018, 2018, 2019]) == (2018, 2019, 2020)
    with pytest.raises(ValueError, match="At least one season"):
        normalize_seasons([])


@pytest.mark.parametrize(
    "changes, expected",
    [
        ({}, True),
        ({"play_type": "run"}, True),
        ({"is_deleted": True}, False),
        ({"epa": None}, False),
        ({"play_type": "no_play"}, False),
        ({"play_type": "kickoff"}, False),
        ({"play_type": "punt"}, False),
        ({"play_type": "extra_point"}, False),
        ({"play_type": "field_goal"}, False),
        ({"play_type": "qb_kneel"}, False),
        ({"play_type": "qb_spike"}, False),
        ({"play_type": None}, False),
        ({"possession_team_id": None}, False),
        ({"defense_team_id": None}, False),
    ],
)
def test_eligible_filter(event_factory, changes, expected):
    assert is_eligible_play(event_factory(**changes)) is expected


@pytest.mark.parametrize("epa, successes", [(1.2, 1), (0, 0), (-0.3, 0)])
def test_success_definition(event_factory, epa, successes):
    metrics = calculate_metrics([event_factory(epa=epa)])
    assert metrics["successes"] == successes
    assert metrics["success_rate"] == successes


@pytest.mark.parametrize(
    "play_type, yards, expected",
    [
        ("pass", 20, True),
        ("pass", 19, False),
        ("run", 10, True),
        ("run", 9, False),
        ("pass", None, False),
        ("run", None, False),
    ],
)
def test_explosive_boundaries(event_factory, play_type, yards, expected):
    assert is_explosive(event_factory(play_type=play_type, yards_gained=yards)) is expected


def test_dropback_and_rush_denominators(event_factory):
    events = [
        event_factory(1),
        event_factory(2, play_type="run", qb_dropback=False),
        event_factory(3, play_type="run", qb_scramble=True),
        event_factory(4, qb_dropback=None),
    ]
    metrics = calculate_metrics(events)
    assert metrics["plays"] == 4
    assert metrics["dropbacks"] == 2
    assert metrics["designed_rushes"] == 1
    assert metrics["dropback_rate"] == pytest.approx(2 / 3)
    assert metrics["neutral_dropback_rate"] == pytest.approx(2 / 3)
    unclassified = calculate_metrics([event_factory(qb_dropback=None)])
    assert unclassified["dropback_rate"] is None
    assert unclassified["neutral_dropback_rate"] is None
    rush = calculate_metrics([event_factory(play_type="run", qb_dropback=False, qb_scramble=None)])
    assert rush["designed_rushes"] == 1
    assert rush["dropback_rate"] == 0.0


@pytest.mark.parametrize(
    "quarter, score, expected",
    [
        (1, -7, True),
        (2, 0, True),
        (3, 7, True),
        (4, 0, False),
        (5, 0, False),
        (1, -8, False),
        (3, 8, False),
        (2, None, False),
    ],
)
def test_neutral_boundaries(event_factory, quarter, score, expected):
    assert is_neutral(event_factory(quarter=quarter, score_differential=score)) is expected


def test_neutral_subset_counts(event_factory):
    events = [
        event_factory(1, score_differential=-7),
        event_factory(2, play_type="run", qb_dropback=False, score_differential=7),
        event_factory(3, quarter=4),
        event_factory(4, score_differential=8),
    ]
    metrics = calculate_metrics(events)
    assert metrics["neutral_plays"] == 2
    assert metrics["neutral_dropbacks"] == 1
    assert metrics["neutral_designed_rushes"] == 1
    assert metrics["neutral_dropback_rate"] == 0.5


def test_epa_and_drives(event_factory):
    metrics = calculate_metrics(
        [
            event_factory(1, epa=2),
            event_factory(2, epa=-1),
            event_factory(3, epa=0, drive_number=2),
            event_factory(4, epa=1, drive_number=None),
        ]
    )
    assert metrics["epa_total"] == 2
    assert metrics["epa_per_play"] == 0.5
    assert metrics["drives"] == 2
    assert metrics["plays_per_drive"] == 2.0
    metrics = calculate_metrics([event_factory(drive_number=None)])
    assert metrics["drives"] == 0
    assert metrics["plays_per_drive"] is None


def test_empty_metrics():
    metrics = calculate_metrics([])
    counts = {
        "plays",
        "successes",
        "explosive_plays",
        "dropbacks",
        "designed_rushes",
        "neutral_plays",
        "neutral_dropbacks",
        "neutral_designed_rushes",
        "drives",
    }
    for metric, value in metrics.items():
        if metric in counts:
            assert value == 0
        else:
            assert value is None


def test_clock_average_includes_zero_and_sorts(event_factory):
    events = [
        event_factory(3, quarter_seconds_remaining=880),
        event_factory(1, quarter_seconds_remaining=900),
        event_factory(2, quarter_seconds_remaining=880),
    ]
    assert average_clock_interval(events) == 10.0


@pytest.mark.parametrize(
    "previous_changes, current_changes",
    [
        ({}, {"drive_number": 2}),
        ({"drive_number": None}, {}),
        ({}, {"drive_number": None}),
        ({}, {"quarter": 2}),
        ({"quarter_seconds_remaining": None}, {}),
        ({}, {"quarter_seconds_remaining": None}),
        ({"quarter_seconds_remaining": 800}, {"quarter_seconds_remaining": 810}),
    ],
)
def test_invalid_clock_pairs(event_factory, previous_changes, current_changes):
    assert (
        average_clock_interval(
            [event_factory(1, **previous_changes), event_factory(2, **current_changes)]
        )
        is None
    )


def test_clock_does_not_skip_invalid_eligible_neighbor(event_factory):
    events = [event_factory(1), event_factory(2, quarter_seconds_remaining=None), event_factory(3)]
    assert average_clock_interval(events) is None
    assert average_clock_interval(events[:1]) is None


def test_two_perspectives_and_provenance(event_factory):
    events = [
        event_factory(1, epa=2),
        event_factory(2, play_type="run", yards_gained=10, epa=-1, qb_dropback=False),
        event_factory(3, play_type="run", yards_gained=9, epa=0.5, qb_scramble=True),
        event_factory(4, yards_gained=19, epa=0),
        event_factory(5, possession_team_id=2, defense_team_id=1, epa=-2, drive_number=2),
        event_factory(6, play_type="no_play", possession_team_id=None, defense_team_id=None),
        event_factory(7, is_deleted=True, epa=100),
        event_factory(8, epa=None),
    ]
    rows = calculate_game_features(events)
    assert len(rows) == 2
    home, away = rows
    assert set(home) == set(FEATURE_FIELDS)
    assert (home["team_id"], home["opponent_team_id"], home["is_home"]) == (1, 2, True)
    assert (away["team_id"], away["opponent_team_id"], away["is_home"]) == (2, 1, False)
    assert home["feature_version"] == TEAM_GAME_PBP_FEATURE_VERSION
    assert home["offense_plays"] == 4
    assert home["offense_epa_total"] == 1.5
    assert home["offense_epa_per_play"] == 0.375
    assert home["offense_successes"] == home["offense_explosive_plays"] == 2
    assert home["offense_success_rate"] == home["offense_explosive_rate"] == 0.5
    assert home["offense_dropbacks"] == 3
    assert home["offense_designed_rushes"] == 1
    assert home["offense_dropback_rate"] == 0.75
    assert home["offense_avg_game_clock_seconds_between_plays"] == 10.0
    assert home["defense_epa_allowed_total"] == -2
    for offense, defense in METRIC_COLUMNS.values():
        assert home[offense] == away[defense]
        assert away[offense] == home[defense]
    for row in rows:
        assert row["source_event_count"] == 8
        assert row["source_max_observed_at"] == events[-1]["observed_at"]
        assert len(row["source_fingerprint"]) == 64
    assert home["source_fingerprint"] == away["source_fingerprint"]
    assert calculate_game_features(list(reversed(events))) == rows
    expected = hashlib.sha256(
        json.dumps(
            [[event["event_sequence"], event["source_record_hash"]] for event in events],
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    assert home["source_fingerprint"] == expected
    events[-1]["source_record_hash"] = "f" * 64
    assert calculate_game_features(events)[0]["source_fingerprint"] != expected


def test_structural_only_game_and_eligible_adjacency(event_factory):
    structural = event_factory(
        2, play_type="no_play", possession_team_id=None, defense_team_id=None
    )
    for row in calculate_game_features([structural]):
        assert row["offense_plays"] == row["defense_plays"] == 0
        assert row["offense_epa_total"] is None
        assert row["offense_success_rate"] is None
        assert row["source_event_count"] == 1
    rows = calculate_game_features([event_factory(1), structural, event_factory(3)])
    assert rows[0]["offense_avg_game_clock_seconds_between_plays"] == 20


@pytest.mark.parametrize(
    "changes",
    [
        {"home_team_id": 2},
        {"away_team_id": None},
        {"possession_team_id": 3},
        {"defense_team_id": 3},
        {"defense_team_id": 1},
        {"play_type": "no_play", "is_deleted": True, "possession_team_id": 3},
    ],
)
def test_invalid_relationships(event_factory, changes):
    with pytest.raises(ValueError, match="Game 10"):
        calculate_game_features([event_factory(**changes)])


@pytest.mark.parametrize("changes", [{"game_id": 20}, {"home_team_id": 3}, {"season": 2019}])
def test_inconsistent_metadata(event_factory, changes):
    with pytest.raises(ValueError, match="inconsistent game metadata"):
        calculate_game_features([event_factory(1), event_factory(2, **changes)])


def test_duplicate_and_empty_events(event_factory):
    with pytest.raises(ValueError, match="duplicate event sequence"):
        calculate_game_features([event_factory(), event_factory()])
    with pytest.raises(ValueError, match="without source events"):
        calculate_game_features([])
