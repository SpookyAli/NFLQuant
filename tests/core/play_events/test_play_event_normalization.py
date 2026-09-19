"""Pure canonical play normalization and resolution tests."""

from datetime import UTC, datetime

import pytest

from nfl_quant.core.play_events.normalization import (
    GameMapping,
    build_event_values,
    build_game_mapping_index,
    build_team_mapping_index,
    normalize_binary_flag,
    normalize_play_deleted,
    normalize_seasons,
    parse_game_clock,
)


@pytest.fixture
def raw_play():
    return {
        "source_game_id": "2018_01_ATL_PHI",
        "source_play_id": 36,
        "source_drive": 1,
        "qtr": 1,
        "down": 1,
        "game_clock": "12:34",
        "posteam": "PHI",
        "defteam": "ATL",
        "ydstogo": 10.0,
        "play_type": "pass",
        "description": "Pass complete",
        "yardline_100": 75.0,
        "yards_gained": 12.0,
        "shotgun": 1,
        "no_huddle": 0,
        "qb_dropback": 1.0,
        "qb_scramble": None,
        "pass_length": "short",
        "pass_location": "left",
        "air_yards": 6.0,
        "yards_after_catch": 6.0,
        "run_location": None,
        "run_gap": None,
        "score_differential": 0.0,
        "ep": 1.2,
        "epa": 0.8,
        "wp": 0.51,
        "wpa": 0.01,
        "source_id": 1,
        "ingestion_run_id": 10,
        "source_record_hash": "a" * 64,
        "observed_at": datetime(2026, 9, 18, tzinfo=UTC),
    }


GAMES = {"2018_01_ATL_PHI": GameMapping(100, 2, 3)}
TEAMS = {"PHI": 2, "ATL": 3, "BUF": 4}


def test_normalize_seasons():
    assert normalize_seasons([2020, 2018, 2020, 2019]) == (2018, 2019, 2020)
    with pytest.raises(ValueError, match="At least one season"):
        normalize_seasons([])


@pytest.mark.parametrize(
    "value, expected", [("15:00", 900), ("12:34", 754), ("00:00", 0), (None, None)]
)
def test_game_clock(value, expected):
    assert parse_game_clock(value) == expected


@pytest.mark.parametrize(
    "value", ["12:60", "bad", "15:01", "16:00", "-1:00", "1:2", " 12:34", "12:34\n", 900]
)
def test_invalid_game_clock(value):
    with pytest.raises(ValueError):
        parse_game_clock(value)


@pytest.mark.parametrize(
    "value, expected", [(None, None), (0, False), (1, True), (0.0, False), (1.0, True)]
)
def test_binary_flags(value, expected):
    assert normalize_binary_flag(value) is expected


@pytest.mark.parametrize("value", [2, -1, 0.5, "0", "1", float("nan"), [], {}])
def test_invalid_flags(value):
    with pytest.raises(ValueError):
        normalize_binary_flag(value)
    with pytest.raises(ValueError):
        normalize_play_deleted(value)


@pytest.mark.parametrize(
    "value, expected", [(None, False), (0, False), (1, True), (0.0, False), (1.0, True)]
)
def test_play_deleted(value, expected):
    assert normalize_play_deleted(value) is expected
    assert normalize_play_deleted() is False


def test_mapping_indexes():
    assert build_game_mapping_index(
        [
            {
                "external_id": "game",
                "game_id": 10,
                "home_team_id": 2,
                "away_team_id": 3,
            }
        ]
    ) == {"game": GameMapping(10, 2, 3)}
    assert build_team_mapping_index([{"external_id": "PHI", "team_id": 2}]) == {"PHI": 2}


def test_build_event_values(raw_play):
    values = build_event_values(raw_play, GAMES, TEAMS)
    assert values["game_id"] == 100
    assert values["event_sequence"] == 36
    assert values["drive_number"] == values["quarter"] == values["down"] == 1
    assert values["quarter_seconds_remaining"] == 754
    assert values["possession_team_id"] == 2
    assert values["defense_team_id"] == 3
    assert values["yards_to_go"] == 10.0
    assert values["shotgun"] is True
    assert values["no_huddle"] is False
    assert values["qb_dropback"] is True
    assert values["qb_scramble"] is None
    assert values["is_deleted"] is False
    for field in (
        "ep",
        "epa",
        "wp",
        "wpa",
        "source_id",
        "ingestion_run_id",
        "source_record_hash",
        "observed_at",
        "description",
    ):
        assert values[field] == raw_play[field]


def test_structural_play(raw_play):
    raw_play.update(posteam=None, defteam=None, down=None, source_drive=None, game_clock=None)
    values = build_event_values(raw_play, GAMES, TEAMS)
    for field in (
        "possession_team_id",
        "defense_team_id",
        "down",
        "drive_number",
        "game_clock",
        "quarter_seconds_remaining",
    ):
        assert values[field] is None


def test_deleted_event_remains(raw_play):
    raw_play["play_deleted"] = 1
    assert build_event_values(raw_play, GAMES, TEAMS)["is_deleted"] is True


def test_unresolved_game(raw_play):
    with pytest.raises(ValueError, match="No canonical game mapping.*2018_01_ATL_PHI"):
        build_event_values(raw_play, {}, TEAMS)


@pytest.mark.parametrize("field", ["posteam", "defteam"])
def test_unresolved_team(raw_play, field):
    raw_play[field] = "UNKNOWN"
    with pytest.raises(ValueError, match=f"No canonical team mapping for {field}"):
        build_event_values(raw_play, GAMES, TEAMS)


@pytest.mark.parametrize("field", ["posteam", "defteam"])
def test_wrong_participant(raw_play, field):
    raw_play[field] = "BUF"
    with pytest.raises(ValueError, match="not a game participant"):
        build_event_values(raw_play, GAMES, TEAMS)


def test_same_teams(raw_play):
    raw_play["defteam"] = "PHI"
    with pytest.raises(ValueError, match="must be different"):
        build_event_values(raw_play, GAMES, TEAMS)


@pytest.mark.parametrize(
    "field, value",
    [
        ("qtr", None),
        ("down", 0),
        ("down", 5),
        ("source_play_id", -1),
        ("source_play_id", 1.5),
        ("source_drive", 1.5),
    ],
)
def test_invalid_structural_fields(raw_play, field, value):
    raw_play[field] = value
    with pytest.raises(ValueError, match="game '2018_01_ATL_PHI', play"):
        build_event_values(raw_play, GAMES, TEAMS)
