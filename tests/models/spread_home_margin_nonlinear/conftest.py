"""Synthetic logical matrix rows for the controlled HGB ablation."""

from datetime import UTC, datetime

import pytest
from threadpoolctl import threadpool_limits

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MODEL_FEATURE_COLUMNS,
)


@pytest.fixture(autouse=True)
def bounded_test_threads():
    """Avoid thread launch overhead for tiny synthetic fits; model settings stay fixed."""
    with threadpool_limits(limits=1):
        yield


@pytest.fixture
def nonlinear_rows():
    rows = []
    for season in (2018, 2019, 2020):
        for index in range(3):
            game_id = 1 + (season - 2018) * 3 + index
            row = {
                field: float(((game_id + 2) * (i + 3)) % 11) / 10
                for i, field in enumerate(MODEL_FEATURE_COLUMNS)
            }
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
            row[MODEL_FEATURE_COLUMNS[-1]] = None
            rows.append(row)
    return rows
