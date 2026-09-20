"""Small canonical schedules, without database access."""

from datetime import UTC, datetime, timedelta

import pytest


@pytest.fixture
def game_factory():
    def make(gid=1, day=0, **changes):
        row = dict(
            game_id=gid,
            season=2024,
            season_phase="regular",
            game_status="final",
            kickoff_at=datetime(2024, 9, 1, 17, tzinfo=UTC) + timedelta(days=day),
            home_team_id=10,
            away_team_id=20,
        )
        row.update(changes)
        return row

    return make
