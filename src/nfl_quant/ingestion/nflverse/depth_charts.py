"""One source partition per load; separate weekly and snapshot raw storage."""

from dataclasses import dataclass
from datetime import UTC, datetime

import nflreadpy as nfl
from sqlalchemy import text

from nfl_quant.core.players.identity import PlayerStore, resolve_player
from nfl_quant.features.team_game_pbp.definitions import normalize_seasons
from nfl_quant.ingestion.hashing import canonical_json
from nfl_quant.ingestion.nflverse.depth_chart_contract import (
    SNAPSHOT_FIELDS,
    WEEKLY_FIELDS,
    adapt_depth_chart,
)
from nfl_quant.ingestion.nflverse.repository import (
    create_ingestion_run,
    ensure_nflverse_source,
    mark_ingestion_failed,
    mark_ingestion_succeeded,
)


@dataclass(frozen=True)
class DepthChartIngestionResult:
    ingestion_run_id: int
    records_extracted: int
    records_inserted: int


def insert_records(connection, *, season, records, source_id, ingestion_run_id):
    """Insert source versions, and resolve all identifiers in the same season transaction."""
    era = "weekly" if season <= 2024 else "snapshot"
    store = PlayerStore(connection)
    inserted = 0
    for row in records:
        resolve_player(store, gsis_id=row.get("gsis_id"), espn_id=row.get("espn_id"))
        params = {**row, "source_id": source_id, "ingestion_run_id": ingestion_run_id}
        params["raw_payload"] = canonical_json(row["raw_payload"])
        fields = tuple(params)
        values = ["CAST(:raw_payload AS jsonb)" if f == "raw_payload" else f":{f}" for f in fields]
        inserted += connection.execute(
            text(f"""
            INSERT INTO raw.nflverse_depth_chart_{era} ({", ".join(fields)})
            VALUES ({", ".join(values)})
            ON CONFLICT (source_id, source_partition_season, source_record_hash) DO NOTHING
        """),
            params,
        ).rowcount
    return inserted


def ingest_depth_charts(engine, seasons):
    """Load explicit partitions individually; successful seasons survive a later failure."""
    seasons = normalize_seasons(seasons)
    with engine.begin() as connection:
        source_id = ensure_nflverse_source(connection)
        run_id = create_ingestion_run(
            connection,
            source_id=source_id,
            dataset_name="depth_charts",
            seasons=seasons,
            started_at=datetime.now(UTC),
        )
    extracted = inserted = 0
    try:
        for season in seasons:
            frame = nfl.load_depth_charts([season])
            extracted += frame.height
            required = set(WEEKLY_FIELDS) if season <= 2024 else {*SNAPSHOT_FIELDS, "dt"}
            if required - set(frame.columns):
                raise ValueError(
                    f"Missing depth-chart columns: {sorted(required - set(frame.columns))}"
                )
            observed = datetime.now(UTC)
            count = 0
            with engine.begin() as connection:
                for batch in frame.iter_slices(n_rows=1000):
                    records = [
                        adapt_depth_chart(row, source_partition_season=season, observed_at=observed)
                        for row in batch.to_dicts()
                    ]
                    count += insert_records(
                        connection,
                        season=season,
                        records=records,
                        source_id=source_id,
                        ingestion_run_id=run_id,
                    )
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
    return DepthChartIngestionResult(run_id, extracted, inserted)
