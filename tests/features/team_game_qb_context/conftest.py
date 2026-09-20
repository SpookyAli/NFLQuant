"""Small explicit QB1 source and canonical game fixtures."""

from datetime import UTC, datetime, timedelta

import pytest


@pytest.fixture
def game_factory():
    def game(game_id=1, season=2024, week=1, kickoff=None):
        return {
            "game_id": game_id,
            "season": season,
            "week": week,
            "kickoff_at": kickoff
            or datetime(season, 9, 1, tzinfo=UTC) + timedelta(days=7 * (week - 1)),
            "home_team_id": 1,
            "away_team_id": 2,
            "season_phase": "regular",
            "round_code": None,
            "game_status": "scheduled",
        }

    return game


@pytest.fixture
def source_factory():
    def source(player=11, season=2024, week=1, **kwargs):
        row = {
            "source_era": "weekly" if season <= 2024 else "snapshot",
            "team_id": 1,
            "season": season,
            "week": week,
            "source_partition_season": season,
            "game_type": "REG",
            "formation": "Offense",
            "depth_position": "QB",
            "depth_team": "1",
            "player_id": player,
            "source_record_hash": f"{season}/{week}/{player}",
            "observed_at": datetime(2026, 9, 1, tzinfo=UTC),
            "snapshot_at": datetime(season, 8, 31, tzinfo=UTC),
            "pos_abb": "QB",
            "pos_rank": 1,
        }
        row.update(kwargs)
        return row

    return source
