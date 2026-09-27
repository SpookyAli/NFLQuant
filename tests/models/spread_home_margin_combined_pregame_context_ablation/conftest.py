"""Synthetic published rows; no database, model, or network."""

from datetime import UTC, datetime

import pytest

from nfl_quant.features.team_game_pregame_context.definitions import (
    TEAM_CONTEXT_PREDICTORS,
    UPSTREAM_FINGERPRINT_FIELDS,
)
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation.dataset import (
    UPSTREAM_VERSIONS,
)
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation.definitions import (
    CONTEXT_VERSION,
    CONTROL_COLUMNS,
    GAME_MODEL_MATRIX_VERSION,
    GAME_VENUE_VERSION,
)


@pytest.fixture
def inputs():
    matrix = dict.fromkeys(CONTROL_COLUMNS, 0.5)
    matrix.update(
        game_id=1,
        season=2024,
        kickoff_at=datetime(2024, 9, 1, tzinfo=UTC),
        home_team_id=10,
        away_team_id=20,
        matrix_version=GAME_MODEL_MATRIX_VERSION,
        game_status="final",
        target_home_margin=7,
        source_fingerprint="matrix",
    )
    matrix[CONTROL_COLUMNS[0]] = None
    venue = dict(
        game_id=1,
        season=2024,
        target_kickoff_at=matrix["kickoff_at"],
        feature_version=GAME_VENUE_VERSION,
        venue_id=30,
        venue_elevation_m=100.0,
        international_venue_flag=False,
        source_fingerprint="game-venue",
        venue_source_fingerprint="different-venue-reference",
    )
    contexts = []
    for home, team, opponent in ((True, 10, 20), (False, 20, 10)):
        row = dict.fromkeys(TEAM_CONTEXT_PREDICTORS, 0)
        row.update(UPSTREAM_VERSIONS)
        row.update(dict.fromkeys(UPSTREAM_FINGERPRINT_FIELDS, "upstream"))
        row.update(
            game_id=1,
            season=2024,
            target_kickoff_at=matrix["kickoff_at"],
            team_id=team,
            opponent_team_id=opponent,
            is_home=home,
            feature_version=CONTEXT_VERSION,
            source_fingerprint=f"context-{team}",
            qb1_resolution_status="resolved",
            qb1_candidate_count=1,
            qb1_player_id=100,
            availability_coverage_status="present",
            availability_source_time_basis="source_modified",
            rest_hours_since_previous_kickoff=168.0,
            short_rest_flag=False,
            extended_rest_flag=False,
            anchor_venue_id=30,
            target_venue_id=30,
            game_venue_source_fingerprint="game-venue",
        )
        contexts.append(row)
    return [matrix], contexts, [venue]
