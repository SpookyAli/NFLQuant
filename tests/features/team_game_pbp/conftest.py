"""Canonical event fixtures for completed-game feature tests."""

from datetime import UTC, datetime, timedelta

import pytest


@pytest.fixture
def event_factory():
    def make(sequence=1, **changes):
        event = {
            "play_event_id": sequence,
            "game_id": 10,
            "event_sequence": sequence,
            "drive_number": 1,
            "quarter": 1,
            "quarter_seconds_remaining": 900 - sequence * 10,
            "possession_team_id": 1,
            "defense_team_id": 2,
            "play_type": "pass",
            "yards_gained": 20.0,
            "qb_dropback": True,
            "qb_scramble": False,
            "score_differential": 0.0,
            "epa": 1.0,
            "is_deleted": False,
            "source_record_hash": f"{sequence:064x}",
            "observed_at": datetime(2026, 9, 18, tzinfo=UTC) + timedelta(seconds=sequence),
            "home_team_id": 1,
            "away_team_id": 2,
            "season": 2018,
        }
        event.update(changes)
        return event

    return make
