"""Tests for NFLverse play-by-play adaptation."""

from datetime import UTC, datetime

import pytest

from nfl_quant.ingestion.nflverse.pbp import (
    adapt_pbp_payload,
)


def build_payload() -> dict[str, object]:
    """Build a representative NFLverse PBP source record."""

    return {
        "game_id": "2018_01_ATL_PHI",
        "play_id": 75.0,
        "drive": 1.0,
        "old_game_id": "2018090600",
        "season": 2018,
        "season_type": "REG",
        "week": 1,
        "home_team": "PHI",
        "away_team": "ATL",
        "posteam": "ATL",
        "defteam": "PHI",
        "qtr": 1.0,
        "down": 1.0,
        "time": "15:00",
        "ydstogo": 10.0,
        "yardline_100": 75.0,
        "desc": "M.Ryan pass short right.",
        "play_type": "pass",
        "yards_gained": 10.0,
        "shotgun": 1.0,
        "no_huddle": 0.0,
        "qb_dropback": 1.0,
        "qb_scramble": 0.0,
        "pass_length": "short",
        "pass_location": "right",
        "air_yards": 8.0,
        "yards_after_catch": 2.0,
        "run_location": None,
        "run_gap": None,
        "score_differential": 0.0,
        "ep": 0.5,
        "epa": 0.850118,
        "wp": 0.43,
        "wpa": 0.02,
        "passer_player_name": "Matt Ryan",
    }


def test_pbp_adapter_maps_source_fields() -> None:
    payload = build_payload()

    observed_at = datetime(
        2026,
        9,
        18,
        20,
        0,
        tzinfo=UTC,
    )

    record = adapt_pbp_payload(
        payload,
        observed_at=observed_at,
    )

    assert (
        record["source_game_id"]
        == "2018_01_ATL_PHI"
    )
    assert record["source_play_id"] == 75
    assert record["source_drive"] == 1
    assert record["qtr"] == 1
    assert record["down"] == 1
    assert record["shotgun"] == 1
    assert record["air_yards"] == 8.0
    assert record["observed_at"] == observed_at

    assert (
        record["raw_payload"]["passer_player_name"]
        == "Matt Ryan"
    )

    assert len(
        record["source_record_hash"]
    ) == 64


def test_pbp_adapter_allows_structural_nulls() -> None:
    payload = build_payload()

    payload["drive"] = None
    payload["down"] = None
    payload["posteam"] = None
    payload["defteam"] = None
    payload["play_type"] = None

    record = adapt_pbp_payload(
        payload,
        observed_at=datetime.now(UTC),
    )

    assert record["source_drive"] is None
    assert record["down"] is None
    assert record["posteam"] is None
    assert record["defteam"] is None
    assert record["play_type"] is None


def test_pbp_adapter_rejects_non_integer_play_id() -> None:
    payload = build_payload()
    payload["play_id"] = 75.5

    with pytest.raises(
        ValueError,
        match="play_id is not integer-valued",
    ):
        adapt_pbp_payload(
            payload,
            observed_at=datetime.now(UTC),
        )


def test_pbp_adapter_requires_game_id() -> None:
    payload = build_payload()
    payload["game_id"] = None

    with pytest.raises(
        ValueError,
        match="missing game_id",
    ):
        adapt_pbp_payload(
            payload,
            observed_at=datetime.now(UTC),
        )


def test_pbp_adapter_requires_timezone_aware_observation() -> None:
    payload = build_payload()

    with pytest.raises(
        ValueError,
        match="observed_at must be timezone-aware",
    ):
        adapt_pbp_payload(
            payload,
            observed_at=datetime(
                2026,
                9,
                18,
                20,
                0,
            ),
        )