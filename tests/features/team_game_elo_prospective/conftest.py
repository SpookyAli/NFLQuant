"""Synthetic canonical event factory."""

from datetime import UTC, datetime, timedelta

import pytest


@pytest.fixture
def game():
    def make(game_id=1, day=0, **overrides):
        row = dict(
            game_id=game_id,
            season=2018,
            season_phase="regular",
            week=1,
            kickoff_at=datetime(2018, 9, 1, tzinfo=UTC) + timedelta(days=day),
            home_team_id=1,
            away_team_id=2,
            neutral_site=True,
            game_status="scheduled",
        )
        row.update(overrides)
        return row

    return make
