"""Season-atomic ingestion of immutable source versions with first-observation clocks."""

from dataclasses import dataclass
from datetime import UTC, datetime

import nflreadpy as nfl
from sqlalchemy import text

from nfl_quant.core.players.identity import PlayerStore, resolve_player
from nfl_quant.features.player_game_availability.contract import status
from nfl_quant.features.team_game_availability.definitions import check_options
from nfl_quant.features.team_game_pbp.definitions import normalize_seasons
from nfl_quant.ingestion.nflverse.injury_contract import adapt_injury, validate_schema
from nfl_quant.ingestion.nflverse.repository import (
    create_ingestion_run,
    ensure_nflverse_source,
    mark_ingestion_failed,
    mark_ingestion_succeeded,
)


@dataclass(frozen=True)
class IngestionResult:
    ingestion_run_id: int
    records_extracted: int
    records_inserted: int


def insert_records(connection, records, source_id, run_id):
    store = PlayerStore(connection)
    inserted = 0
    for row in records:
        status(row["report_status"])
        status(row["practice_status"], practice=True)
        resolve_player(store, gsis_id=row["gsis_id"])
        params = dict(row, source_id=source_id, ingestion_run_id=run_id)
        fields = tuple(params)
        inserted += connection.execute(
            text(
                f"INSERT INTO raw.nflverse_injury_report ({', '.join(fields)}) "
                f"VALUES ({', '.join(':' + k for k in fields)}) "
                "ON CONFLICT (source_partition_season, source_record_hash) DO NOTHING"
            ),
            params,
        ).rowcount
    return inserted


def ingest_injuries(engine, seasons, *, batch_size=1000):
    check_options(batch_size, "reject")
    seasons = normalize_seasons(seasons)
    with engine.begin() as connection:
        source_id = ensure_nflverse_source(connection)
        run_id = create_ingestion_run(
            connection,
            source_id=source_id,
            dataset_name="injuries",
            seasons=seasons,
            started_at=datetime.now(UTC),
        )
    extracted = inserted = 0
    try:
        for season in seasons:
            count = 0
            with engine.begin() as connection:
                # Serialize before fetching: a later observer must not win the insert race
                # and permanently hide the earlier first-observation clock.
                connection.execute(
                    text("SELECT pg_advisory_xact_lock(736241903, :season)"),
                    {"season": season},
                )
                frame = nfl.load_injuries([season])
                observed = datetime.now(UTC)
                validate_schema(frame, season)
                extracted += frame.height
                for batch in frame.iter_slices(n_rows=batch_size):
                    rows = [
                        adapt_injury(r, season=season, observed_at=observed)
                        for r in batch.to_dicts()
                    ]
                    count += insert_records(connection, rows, source_id, run_id)
            inserted += count
        with engine.begin() as connection:
            mark_ingestion_succeeded(
                connection,
                ingestion_run_id=run_id,
                records_extracted=extracted,
                records_inserted=inserted,
                finished_at=datetime.now(UTC),
            )
    except Exception as exc:
        with engine.begin() as connection:
            mark_ingestion_failed(
                connection,
                ingestion_run_id=run_id,
                records_extracted=extracted,
                records_inserted=inserted,
                error_message=f"{type(exc).__name__}: {exc}",
                finished_at=datetime.now(UTC),
            )
        raise
    return IngestionResult(run_id, extracted, inserted)
