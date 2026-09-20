"""Canonical game, pregame pair, and label fixtures."""

from datetime import UTC, datetime, timedelta

import pytest

from nfl_quant.features.team_game_pbp.definitions import TEAM_GAME_PBP_FEATURE_VERSION
from nfl_quant.features.team_game_pregame_pbp.definitions import (
    TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
)
from nfl_quant.features.team_game_qb_context.definitions import (
    PREDICTIVE_FEATURE_COLUMNS,
    QB_CONTEXT_VERSION,
)
from nfl_quant.models.game_feature_matrix.definitions import ROLLING_FIELDS


@pytest.fixture
def matrix_source_factory():
    def make(game_id=10, status="final"):
        kickoff = datetime(2018, 9, 9, 17, tzinfo=UTC)
        game = {
            "game_id": game_id,
            "season": 2018,
            "season_phase": "regular",
            "week": 1,
            "kickoff_at": kickoff,
            "home_team_id": 1,
            "away_team_id": 2,
            "game_status": status,
            "neutral_site": False,
        }
        source = {"game": game, "pair_count": 2}
        for side, team, opponent in (("home", 1, 2), ("away", 2, 1)):
            source[side] = {
                "game_id": game_id,
                "team_id": team,
                "opponent_team_id": opponent,
                "is_home": side == "home",
                "target_kickoff_at": kickoff,
                "feature_version": TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
                "source_feature_version": TEAM_GAME_PBP_FEATURE_VERSION,
                "history_games_prior": 5 + team,
                "season_games_prior": 2 + team,
                "l3_games": 3,
                "l5_games": 5,
                "season_games": 2 + team,
                "source_fingerprint": str(team) * 64,
                "updated_at": datetime(2026, 9, 1, tzinfo=UTC) + timedelta(seconds=team),
                **{
                    field: None if i % 7 == 0 else (i + team) / 100
                    for i, field in enumerate(ROLLING_FIELDS)
                },
            }
        source["result"] = {"game_id": game_id, "home_score": 24, "away_score": 17}
        return source

    return make


@pytest.fixture
def v2_source_factory(matrix_source_factory):
    def make(game_id=10, status="final"):
        source = matrix_source_factory(game_id, status)
        source["qb_pair_count"] = 2
        for side in ("home", "away"):
            qb = {
                f: source[side][f]
                for f in (
                    "game_id",
                    "team_id",
                    "opponent_team_id",
                    "is_home",
                    "target_kickoff_at",
                    "updated_at",
                    "source_fingerprint",
                )
            }
            qb.update(feature_version=QB_CONTEXT_VERSION, qb1_resolution_status="missing")
            qb.update(dict.fromkeys(PREDICTIVE_FEATURE_COLUMNS))
            qb["team_qb1_changes_season_prior"] = 0
            source[f"{side}_qb"] = qb
        return source

    return make
