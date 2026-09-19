"""Small labeled matrix fixtures; no live database or historical training data."""

from datetime import UTC, datetime

import pytest

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MODEL_FEATURE_COLUMNS,
)


@pytest.fixture
def spread_row_factory():
    def make(game_id=1, season=2018, **changes):
        row = {field: float(game_id % 5) for field in MODEL_FEATURE_COLUMNS}
        row.update(
            {
                "game_id": game_id,
                "season": season,
                "season_phase": "regular",
                "week": 1,
                "kickoff_at": datetime(season, 9, 1, tzinfo=UTC),
                "home_team_id": 1,
                "away_team_id": 2,
                "matrix_version": GAME_MODEL_MATRIX_VERSION,
                "game_status": "final",
                "source_fingerprint": f"{game_id:064x}",
                "target_home_margin": float(game_id % 7 - 3),
                "neutral_site": False,
                "is_postseason": False,
            }
        )
        row.update(changes)
        return row

    return make


@pytest.fixture
def spread_rows(spread_row_factory):
    return [
        spread_row_factory(1 + index + 3 * (season - 2018), season)
        for season in (2018, 2019, 2020)
        for index in range(3)
    ]
