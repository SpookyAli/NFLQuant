"""Small synthetic Matrix V1 and retained Elo populations."""

from datetime import UTC, datetime

import pytest

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MODEL_FEATURE_COLUMNS,
)
from nfl_quant.models.spread_home_margin_elo_context_ablation.definitions import (
    COHORTS,
    ELO_CONTEXT_VERSION,
    Cohort,
)


@pytest.fixture
def cohort():
    return Cohort("synthetic", (2018,), COHORTS["primary"].temporal_standard)


@pytest.fixture
def population():
    matrix = {
        **dict.fromkeys(MODEL_FEATURE_COLUMNS, 1.25),
        "game_id": 11,
        "season": 2018,
        "season_phase": "regular",
        "week": 1,
        "kickoff_at": datetime(2018, 9, 9, 17, tzinfo=UTC),
        "home_team_id": 1,
        "away_team_id": 2,
        "matrix_version": GAME_MODEL_MATRIX_VERSION,
        "game_status": "final",
        "source_fingerprint": "matrix-11",
        "target_home_margin": 7,
    }
    elo = [
        {
            "game_id": 11,
            "team_id": team,
            "opponent_team_id": opponent,
            "season": 2018,
            "season_phase": "regular",
            "week": 1,
            "target_kickoff_at": matrix["kickoff_at"],
            "is_home": home,
            "neutral_site": False,
            "feature_version": ELO_CONTEXT_VERSION,
            "pregame_elo_rating": rating,
            "games_prior": 12,
            "season_games_prior": 0,
            "source_fingerprint": f"elo-11-{team}",
        }
        for team, opponent, home, rating in (
            (1, 2, True, 1532.123456789),
            (2, 1, False, 1478.987654321),
        )
    ]
    return [matrix], elo
