"""Persistence operations for NFLverse schedule ingestion."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from nfl_quant.ingestion.hashing import canonical_json

UPSERT_SOURCE_SQL = text(
    """
    INSERT INTO meta.source (
        source_code,
        source_name,
        source_kind,
        provider,
        is_active
    )
    VALUES (
        'nflverse',
        'nflverse',
        'sports_data',
        'nflverse',
        true
    )
    ON CONFLICT (source_code)
    DO UPDATE SET
        source_name = EXCLUDED.source_name,
        source_kind = EXCLUDED.source_kind,
        provider = EXCLUDED.provider,
        is_active = true
    RETURNING source_id
    """
)


CREATE_INGESTION_RUN_SQL = text(
    """
    INSERT INTO meta.ingestion_run (
        source_id,
        dataset_name,
        status,
        started_at,
        parameters
    )
    VALUES (
        :source_id,
        :dataset_name,
        'running',
        :started_at,
        CAST(:parameters AS jsonb)
    )
    RETURNING ingestion_run_id
    """
)

INSERT_SCHEDULE_SQL = text(
    """
    INSERT INTO raw.nflverse_schedule (
        ingestion_run_id,
        source_id,
        source_game_id,
        season,
        game_type,
        week,
        gameday,
        gametime,
        home_team,
        away_team,
        home_score,
        away_score,
        stadium_id,
        stadium,
        location,
        roof,
        surface,
        temperature,
        wind,
        spread_line,
        total_line,
        away_moneyline,
        home_moneyline,
        away_spread_odds,
        home_spread_odds,
        under_odds,
        over_odds,
        source_updated_at,
        observed_at,
        source_record_hash,
        raw_payload
    )
    VALUES (
        :ingestion_run_id,
        :source_id,
        :source_game_id,
        :season,
        :game_type,
        :week,
        :gameday,
        :gametime,
        :home_team,
        :away_team,
        :home_score,
        :away_score,
        :stadium_id,
        :stadium,
        :location,
        :roof,
        :surface,
        :temperature,
        :wind,
        :spread_line,
        :total_line,
        :away_moneyline,
        :home_moneyline,
        :away_spread_odds,
        :home_spread_odds,
        :under_odds,
        :over_odds,
        :source_updated_at,
        :observed_at,
        :source_record_hash,
        CAST(:raw_payload AS jsonb)
    )
    ON CONFLICT (
        source_id,
        source_game_id,
        source_record_hash
    )
    DO NOTHING
    """
)


MARK_SUCCEEDED_SQL = text(
    """
    UPDATE meta.ingestion_run
    SET
        status = 'succeeded',
        finished_at = :finished_at,
        records_extracted = :records_extracted,
        records_inserted = :records_inserted,
        records_updated = 0,
        records_rejected = 0
    WHERE ingestion_run_id = :ingestion_run_id
    """
)


MARK_FAILED_SQL = text(
    """
    UPDATE meta.ingestion_run
    SET
        status = :status,
        finished_at = :finished_at,
        records_extracted = :records_extracted,
        records_inserted = :records_inserted,
        records_updated = 0,
        records_rejected = 0,
        error_message = :error_message
    WHERE ingestion_run_id = :ingestion_run_id
    """
)


def ensure_nflverse_source(connection: Connection) -> int:
    """Create or refresh the NFLverse source registry record."""

    return connection.execute(UPSERT_SOURCE_SQL).scalar_one()


def create_ingestion_run(
    connection: Connection,
    *,
    source_id: int,
    dataset_name: str,
    seasons: Sequence[int],
    started_at: datetime,
) -> int:
    """Create a running ingestion record."""

    if not dataset_name.strip():
        raise ValueError(
            "dataset_name must not be empty."
        )

    parameters = canonical_json(
        {"seasons": list(seasons)}
    )

    return connection.execute(
        CREATE_INGESTION_RUN_SQL,
        {
            "source_id": source_id,
            "dataset_name": dataset_name,
            "started_at": started_at,
            "parameters": parameters,
        },
    ).scalar_one()


def insert_schedule_records(
    connection: Connection,
    *,
    source_id: int,
    ingestion_run_id: int,
    records: Sequence[Mapping[str, Any]],
) -> int:
    """Insert versioned raw schedule records and return inserted count."""

    inserted = 0

    for record in records:
        parameters = dict(record)
        parameters["source_id"] = source_id
        parameters["ingestion_run_id"] = ingestion_run_id
        parameters["raw_payload"] = canonical_json(
            record["raw_payload"]
        )

        result = connection.execute(
            INSERT_SCHEDULE_SQL,
            parameters,
        )

        inserted += result.rowcount

    return inserted


def mark_ingestion_succeeded(
    connection: Connection,
    *,
    ingestion_run_id: int,
    records_extracted: int,
    records_inserted: int,
    finished_at: datetime,
) -> None:
    """Mark an ingestion run as successfully completed."""

    connection.execute(
        MARK_SUCCEEDED_SQL,
        {
            "ingestion_run_id": ingestion_run_id,
            "finished_at": finished_at,
            "records_extracted": records_extracted,
            "records_inserted": records_inserted,
        },
    )


def mark_ingestion_failed(
    connection: Connection,
    *,
    ingestion_run_id: int,
    records_extracted: int | None,
    error_message: str,
    finished_at: datetime,
    records_inserted: int = 0,
) -> None:
    """Mark an ingestion run as failed or partially completed."""

    status = (
        "partial"
        if records_inserted > 0
        else "failed"
    )

    connection.execute(
        MARK_FAILED_SQL,
        {
            "ingestion_run_id": ingestion_run_id,
            "status": status,
            "finished_at": finished_at,
            "records_extracted": records_extracted,
            "records_inserted": records_inserted,
            "error_message": error_message[:4000],
        },
    )