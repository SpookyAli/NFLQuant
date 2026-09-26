"""Published-source fixtures; no database or network access."""

from copy import deepcopy
from datetime import UTC, datetime

import pytest

from nfl_quant.features.team_game_pregame_context.definitions import (
    QB_PREDICTORS,
)
from nfl_quant.features.team_game_qb_context.builder import build_context_rows
from nfl_quant.features.team_game_qb_context.validation import validate_context


@pytest.fixture
def inputs():
    game = dict(
        game_id=1,
        season=2025,
        game_status="scheduled",
        kickoff_at=datetime(2025, 10, 1, tzinfo=UTC),
        home_team_id=10,
        away_team_id=20,
    )
    qb, availability, rest, travel = [], [], [], []
    for home, team, opponent in ((True, 10, 20), (False, 20, 10)):
        base = dict(
            game_id=1,
            team_id=team,
            opponent_team_id=opponent,
            is_home=home,
            target_kickoff_at=game["kickoff_at"],
            source_fingerprint="a" * 64,
        )
        qb.append(
            dict(
                base,
                feature_version="qb_starter_context_v1",
                source_partition_season=2025,
                source_era="snapshot",
                source_snapshot_at=datetime(2025, 9, 30, tzinfo=UTC),
                qb1_player_id=123,
                qb1_resolution_status="resolved",
                qb1_candidate_count=1,
                **dict.fromkeys(QB_PREDICTORS, 0),
            )
        )
        availability.append(
            dict(
                base,
                feature_version="team_game_availability_v1",
                coverage_status="present",
                source_time_basis="week_aligned_backfill",
                listed_player_count=40,
                selected_player_rows=40,
                report_status_known_count=12,
                report_out_count=1,
                report_doubtful_count=2,
                report_questionable_count=3,
                report_note_count=6,
                practice_status_known_count=22,
                practice_dnp_count=4,
                practice_limited_count=5,
                practice_full_count=6,
                practice_note_count=7,
            )
        )
        rest.append(
            dict(
                base,
                season=2025,
                feature_version="team_game_rest_context_v1",
                rest_hours_since_previous_kickoff=168.0,
                short_rest_flag=False,
                extended_rest_flag=False,
                games_in_prior_14_days=1,
                games_in_prior_21_days=2,
            )
        )
        travel.append(
            dict(
                base,
                season=2025,
                feature_version="team_game_travel_context_v1",
                anchor_venue_id=31,
                target_venue_id=32,
                distance_from_home_anchor_km=10.0,
                timezone_shift_from_home_anchor_hours=-1.0,
                absolute_timezone_shift_from_home_anchor_hours=1.0,
                game_venue_source_fingerprint="v" * 64,
            )
        )
    venue = dict(
        game_id=1,
        season=2025,
        target_kickoff_at=game["kickoff_at"],
        feature_version="game_venue_context_v1",
        venue_id=32,
        venue_elevation_m=20.0,
        international_venue_flag=False,
        source_fingerprint="v" * 64,
    )
    return [[game], qb, availability, rest, travel, [venue]]


@pytest.fixture
def season_inputs(inputs):
    def make(season):
        result = deepcopy(inputs)
        for rows in result:
            for row in rows:
                row["game_id"] = season
                if "season" in row:
                    row["season"] = season
                for field in ("kickoff_at", "target_kickoff_at"):
                    if field in row:
                        row[field] = row[field].replace(year=season)
        for qb in result[1]:
            qb.update(
                source_partition_season=season,
                source_era="weekly" if season <= 2024 else "snapshot",
                source_snapshot_at=None if season <= 2024 else datetime(season, 9, 30, tzinfo=UTC),
            )
        for availability in result[2]:
            availability["source_time_basis"] = (
                "source_modified" if season <= 2024 else "week_aligned_backfill"
            )
        return result

    return make


@pytest.fixture
def cross_partition_inputs(season_inputs):
    result = season_inputs(2026)
    game = result[0][0]
    game.update(week=4, season_phase="regular", round_code=None)
    sources = [
        dict(
            source_era="snapshot",
            team_id=team,
            source_partition_season=2025,
            snapshot_at=datetime(2025, 12, 1, tzinfo=UTC),
            pos_abb="QB",
            pos_rank=1,
            player_id=123,
            source_record_hash=f"retained/{team}",
            observed_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
        for team in (10, 20)
    ]
    # Current partition exists but its records are not eligible before this kickoff.
    sources.append(
        dict(
            sources[0],
            source_partition_season=2026,
            snapshot_at=datetime(2026, 10, 2, tzinfo=UTC),
            source_record_hash="future/10",
        )
    )
    result[1] = build_context_rows([game], sources)
    report = validate_context(
        [game], sources, result[1], {123}, [2026], raw_partition_counts={2026: 1}
    )
    assert report["violations"] == []
    assert all(r["source_partition_season"] == 2025 for r in result[1])
    return result
