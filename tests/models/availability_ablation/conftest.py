"""Synthetic fixed-cohort data; no historical output counts or live database."""

from datetime import UTC, datetime

import pytest

from nfl_quant.features.team_game_availability.definitions import PREDICTORS, VERSION
from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS


@pytest.fixture
def source_rows():
    matrix, availability = [], []
    for season in range(2018, 2026):
        for index in range(3):
            gid = 1 + 3 * (season - 2018) + index
            kickoff = datetime(season, 9, index + 1, tzinfo=UTC)
            row = dict.fromkeys(MODEL_FEATURE_COLUMNS, float(index))
            row.update(
                game_id=gid,
                season=season,
                kickoff_at=kickoff,
                home_team_id=10,
                away_team_id=20,
                matrix_version="game_matrix_v1",
                game_status="final",
                source_fingerprint=f"matrix-{gid}",
                target_home_margin=float(index * 3 - 1),
            )
            matrix.append(row)
            for home, team, opponent in ((True, 10, 20), (False, 20, 10)):
                source = {f: index + j for j, f in enumerate(PREDICTORS)}
                source.update(
                    game_id=gid,
                    team_id=team,
                    opponent_team_id=opponent,
                    is_home=home,
                    target_kickoff_at=kickoff,
                    feature_version=VERSION,
                    coverage_status="present",
                    source_time_basis="source_modified"
                    if season <= 2024
                    else "week_aligned_backfill",
                    source_fingerprint=f"availability-{gid}-{team}",
                )
                availability.append(source)
    return matrix, availability
