"""All-requested-seasons atomic weekly player-stat ingestion, L0 source truth only."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

import nflreadpy as nfl

from nfl_quant.ingestion.nflverse.player_stats_contract import adapt_snapshot, integer
from nfl_quant.ingestion.nflverse.player_stats_repository import lock_partition, persist_records
from nfl_quant.ingestion.nflverse.repository import (
    create_ingestion_run,
    ensure_nflverse_source,
    mark_ingestion_failed,
    mark_ingestion_succeeded,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class IngestionResult:
    ingestion_run_id: int
    source_id: int
    seasons: tuple[int, ...]
    records_extracted: int
    new_versions_inserted: int
    existing_versions_reused: int
    observations_inserted: int
    additional_source_fields: tuple[tuple[int, tuple[str, ...]], ...]


def normalize_seasons(seasons):
    seasons = tuple(sorted({integer(s, "season", 1920, 32767) for s in seasons}))
    if not seasons:
        raise ValueError("Explicit seasons are required")
    return seasons


def ingest_player_stats(engine, seasons, *, batch_size=1000):
    seasons = normalize_seasons(seasons)
    integer(batch_size, "batch_size", 1, 2147483647)
    with engine.begin() as connection:
        source_id = ensure_nflverse_source(connection)
        run_id = create_ingestion_run(
            connection,
            source_id=source_id,
            dataset_name="player_stats_weekly",
            seasons=seasons,
            started_at=datetime.now(UTC),
        )
    extracted = inserted = reused = observations = 0
    additional_fields = []
    try:
        with engine.begin() as connection:
            # Acquire all locks in canonical order before any fetch or observation.
            for season in seasons:
                lock_partition(connection, season)
            for season in seasons:
                frame = nfl.load_player_stats(seasons=[season], summary_level="week")
                observed = datetime.now(UTC)
                extracted += frame.height
                records, extras = adapt_snapshot(frame, season=season, observed_at=observed)
                additional_fields.append((season, extras))
                if extras:
                    logger.info("Player statistics %s additional source fields: %s", season, extras)
                result = persist_records(
                    connection,
                    records,
                    source_id=source_id,
                    ingestion_run_id=run_id,
                    batch_size=int(batch_size),
                )
                inserted += result.new_versions_inserted
                reused += result.existing_versions_reused
                observations += result.observations_inserted
            mark_ingestion_succeeded(
                connection,
                ingestion_run_id=run_id,
                records_extracted=extracted,
                records_inserted=inserted,
                finished_at=datetime.now(UTC),
            )
    except Exception as exc:
        # The whole data transaction rolled back; no committed new versions or memberships.
        # Persist only the exception class so source/network/DB messages cannot leak secrets.
        with engine.begin() as connection:
            mark_ingestion_failed(
                connection,
                ingestion_run_id=run_id,
                records_extracted=extracted,
                records_inserted=0,
                error_message=f"Player statistics ingestion failed: {type(exc).__name__}",
                finished_at=datetime.now(UTC),
            )
        raise
    return IngestionResult(
        run_id,
        source_id,
        seasons,
        extracted,
        inserted,
        reused,
        observations,
        tuple(additional_fields),
    )
