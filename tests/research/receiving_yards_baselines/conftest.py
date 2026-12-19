"""Synthetic genuine DR-08/DR-09 fixtures; no real research files are opened."""

from datetime import UTC, datetime, timedelta

import pytest

from nfl_quant.ingestion.nflverse.player_stats_contract import adapt_player_stats
from nfl_quant.research.player_observations.adapter import adapt_pinned_player_observations
from nfl_quant.research.receiving_yards_baselines.data import Data
from nfl_quant.research.receiving_yards_baselines.models import fit_training
from nfl_quant.research.receiving_yards_dataset.builder import (
    build_retrospective_receiving_yards_dataset,
)

BASE = datetime(2024, 9, 1, tzinfo=UTC)
OBSERVED = datetime(2026, 12, 1, tzinfo=UTC)


def reports(events=None, splits=None):
    if events is None:
        events = [
            dict(
                game=i + 1,
                player=p,
                season=2024,
                kickoff=BASE + timedelta(days=i),
                yards=([-6, 10, 20, 0, 40, -2, 1, 5][i] if p == 1 else i - 4),
                targets=([0, 2, 3, 0, 4, 1, 2, 0][i] if p == 1 else int(i >= 2)),
                receptions=([0, 3, 2, 0, 1, 1, 1, 0][i] if p == 1 else int(i >= 2)),
            )
            for i in range(8)
            for p in (1, 2)
        ]
    bundle = dict(
        snapshots=[],
        memberships=[],
        raw_rows=[],
        game_mappings=[],
        player_mappings=[],
        team_mappings=[
            dict(
                source_id=1,
                external_id="T",
                team_id=1,
                valid_from=None,
                valid_to=None,
                verified=True,
                evidence_id="team",
            )
        ],
        games=[],
        mapping_provenance=dict(
            mapping_snapshot_id="synthetic", resolver_version="test", evidence_sha256="a" * 64
        ),
    )
    for season in sorted({e["season"] for e in events}):
        bundle["snapshots"].append(
            dict(
                source_id=1,
                source_partition_season=season,
                ingestion_run_id=season,
                dataset_name="player_stats_weekly",
                status="succeeded",
                source_row_count=sum(e["season"] == season for e in events),
            )
        )
    for player in sorted({e["player"] for e in events}):
        bundle["player_mappings"].append(
            dict(
                namespace="gsis",
                external_id=str(player),
                player_id=player,
                verified=True,
                unaffected=True,
                evidence_id=f"player-{player}",
            )
        )
    games = {}
    for raw_id, e in enumerate(events, 1):
        payload = dict(
            player_id=str(e["player"]),
            game_id=str(e["game"]),
            team="T",
            season=e["season"],
            season_type="REG",
            week=1,
            targets=e["targets"],
            receptions=e["receptions"],
            receiving_yards=e["yards"],
            receiving_tds=0,
            carries=0,
            rushing_yards=0,
            rushing_tds=0,
        )
        raw = adapt_player_stats(payload, source_partition_season=e["season"], observed_at=OBSERVED)
        bundle["raw_rows"].append(
            dict(raw, raw_player_stats_id=raw_id, source_id=1, ingestion_run_id=e["season"])
        )
        bundle["memberships"].append(
            dict(
                source_id=1,
                source_partition_season=e["season"],
                ingestion_run_id=e["season"],
                raw_player_stats_id=raw_id,
                observed_at=OBSERVED,
            )
        )
        games[e["game"]] = e
    for game, e in games.items():
        bundle["game_mappings"].append(
            dict(
                source_id=1,
                external_id=str(game),
                game_id=game,
                verified=True,
                evidence_id=f"game-{game}",
            )
        )
        bundle["games"].append(
            dict(
                game_id=game,
                season=e["season"],
                season_phase="regular",
                week=1,
                kickoff_at=e["kickoff"],
                home_team_id=1,
                away_team_id=2,
            )
        )
    parent = adapt_pinned_player_observations(**bundle)
    maturity = [
        dict(
            game_id=g,
            parent_research_fingerprint=parent["research_fingerprint"],
            is_final=True,
            statistics_final=True,
            evidence_reference=f"mature-{g}",
        )
        for g in sorted(games)
    ]
    data = build_retrospective_receiving_yards_dataset(
        research_report=parent,
        maturity_evidence=maturity,
        split_configuration=splits
        or dict(
            training_end_at=BASE + timedelta(days=4), validation_end_at=BASE + timedelta(days=6)
        ),
    )
    return parent, data


@pytest.fixture
def make_reports():
    return reports


@pytest.fixture(scope="module")
def raw_reports():
    return reports()


@pytest.fixture(scope="module")
def data(raw_reports):
    return Data.from_reports(*raw_reports, scope="SYNTHETIC")


@pytest.fixture(scope="module")
def fitted(data):
    return fit_training(data)
