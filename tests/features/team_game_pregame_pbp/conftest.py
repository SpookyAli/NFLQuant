"""Small canonical targets and completed team-game source rows."""

from datetime import UTC, datetime, timedelta

import pytest

from nfl_quant.features.team_game_pbp.definitions import TEAM_GAME_PBP_FEATURE_VERSION
from nfl_quant.features.team_game_pregame_pbp.definitions import SOURCE_COUNT_FIELDS


@pytest.fixture
def source_factory():
    def make(game_id=1, **changes):
        row = dict.fromkeys(SOURCE_COUNT_FIELDS, 0)
        row.update(
            {
                "game_id": game_id,
                "team_id": 1,
                "opponent_team_id": 2,
                "feature_version": TEAM_GAME_PBP_FEATURE_VERSION,
                "season": 2018,
                "kickoff_at": datetime(2018, 9, 1, tzinfo=UTC) + timedelta(days=game_id),
                "game_status": "final",
                "offense_plays": 10,
                "offense_epa_total": 2.0,
                "defense_plays": 10,
                "defense_epa_allowed_total": -2.0,
                "offense_avg_game_clock_seconds_between_plays": None,
                "defense_avg_game_clock_seconds_between_plays_allowed": None,
                "updated_at": datetime(2026, 9, 1, tzinfo=UTC) + timedelta(seconds=game_id),
                "source_fingerprint": f"{game_id:064x}",
            }
        )
        row.update(changes)
        return row

    return make


@pytest.fixture
def target_factory():
    def make(game_id=100, **changes):
        row = {
            "game_id": game_id,
            "home_team_id": 1,
            "away_team_id": 2,
            "season": 2018,
            "kickoff_at": datetime(2018, 10, 1, tzinfo=UTC),
            "game_status": "scheduled",
        }
        row.update(changes)
        return row

    return make
