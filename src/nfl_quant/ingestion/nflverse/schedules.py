"""NFLverse schedule extraction, adaptation, and ingestion."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

import nflreadpy as nfl
from sqlalchemy.engine import Engine

from nfl_quant.ingestion.hashing import (
    build_source_record_hash,
    normalize_json_value,
)
from nfl_quant.ingestion.nflverse.repository import (
    create_ingestion_run,
    ensure_nflverse_source,
    insert_schedule_records,
    mark_ingestion_failed,
    mark_ingestion_succeeded,
)

REQUIRED_SOURCE_COLUMNS = {
    "game_id",
    "season",
    "game_type",
    "week",
    "gameday",
    "gametime",
    "away_team",
    "home_team",
    "spread_line",
    "total_line",
}


@dataclass(frozen=True, slots=True)
class ScheduleIngestionResult:
    """Summary of one schedule ingestion run."""

    ingestion_run_id: int
    source_id: int
    records_extracted: int
    records_inserted: int

    @property
    def records_skipped(self) -> int:
        """Return records already present in raw storage."""

        return self.records_extracted - self.records_inserted


def _normalize_seasons(
    seasons: Sequence[int],
) -> tuple[int, ...]:
    normalized = tuple(
        sorted({int(season) for season in seasons})
    )

    if not normalized:
        raise ValueError("At least one season is required.")

    return normalized


def load_schedule_payloads(
    seasons: Sequence[int],
) -> list[dict[str, Any]]:
    """Load schedule records from NFLverse."""

    normalized_seasons = _normalize_seasons(seasons)

    schedules = nfl.load_schedules(
        list(normalized_seasons)
    )

    missing_columns = (
        REQUIRED_SOURCE_COLUMNS
        - set(schedules.columns)
    )

    if missing_columns:
        missing = ", ".join(
            sorted(missing_columns)
        )

        raise ValueError(
            f"NFLverse schedule dataset is missing required columns: {missing}"
        )

    return schedules.to_dicts()


def _optional_date(value: Any) -> date | None:
    if value is None:
        return None

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    return date.fromisoformat(str(value))


def _optional_time(value: Any) -> time | None:
    if value is None:
        return None

    if isinstance(value, time):
        return value

    return time.fromisoformat(str(value))


def _optional_decimal(
    value: Any,
) -> Decimal | None:
    if value is None:
        return None

    return Decimal(str(value))


def adapt_schedule_payload(
    payload: Mapping[str, Any],
    *,
    observed_at: datetime,
) -> dict[str, Any]:
    """Map one NFLverse schedule record to the raw database contract."""

    if observed_at.tzinfo is None:
        raise ValueError(
            "observed_at must be timezone-aware."
        )

    normalized_payload = normalize_json_value(
        payload
    )

    source_game_id = payload.get("game_id")

    if not source_game_id:
        raise ValueError(
            "NFLverse schedule record is missing game_id."
        )

    return {
        "source_game_id": str(source_game_id),
        "season": int(payload["season"]),
        "game_type": str(payload["game_type"]),
        "week": int(payload["week"]),
        "gameday": _optional_date(
            payload.get("gameday")
        ),
        "gametime": _optional_time(
            payload.get("gametime")
        ),
        "home_team": payload.get("home_team"),
        "away_team": payload.get("away_team"),
        "home_score": payload.get("home_score"),
        "away_score": payload.get("away_score"),
        "stadium": payload.get("stadium"),
        "location": payload.get("location"),
        "roof": payload.get("roof"),
        "surface": payload.get("surface"),
        "temperature": _optional_decimal(
            payload.get("temp")
        ),
        "wind": _optional_decimal(
            payload.get("wind")
        ),
        "spread_line": _optional_decimal(
            payload.get("spread_line")
        ),
        "total_line": _optional_decimal(
            payload.get("total_line")
        ),
        "away_moneyline": payload.get(
            "away_moneyline"
        ),
        "home_moneyline": payload.get(
            "home_moneyline"
        ),
        "away_spread_odds": payload.get(
            "away_spread_odds"
        ),
        "home_spread_odds": payload.get(
            "home_spread_odds"
        ),
        "under_odds": payload.get("under_odds"),
        "over_odds": payload.get("over_odds"),
        "source_updated_at": None,
        "observed_at": observed_at,
        "source_record_hash": build_source_record_hash(
            payload
        ),
        "raw_payload": normalized_payload,
    }


def ingest_schedules(
    engine: Engine,
    seasons: Sequence[int],
) -> ScheduleIngestionResult:
    """Ingest NFLverse schedules into versioned raw storage."""

    normalized_seasons = _normalize_seasons(
        seasons
    )

    started_at = datetime.now(UTC)

    with engine.begin() as connection:
        source_id = ensure_nflverse_source(
            connection
        )

        ingestion_run_id = create_ingestion_run(
            connection,
            source_id=source_id,
            dataset_name="schedules",
            seasons=normalized_seasons,
            started_at=started_at,
        )

    records_extracted: int | None = None

    try:
        payloads = load_schedule_payloads(
            normalized_seasons
        )

        records_extracted = len(payloads)

        observed_at = datetime.now(UTC)

        records = [
            adapt_schedule_payload(
                payload,
                observed_at=observed_at,
            )
            for payload in payloads
        ]

        with engine.begin() as connection:
            records_inserted = (
                insert_schedule_records(
                    connection,
                    source_id=source_id,
                    ingestion_run_id=ingestion_run_id,
                    records=records,
                )
            )

            mark_ingestion_succeeded(
                connection,
                ingestion_run_id=ingestion_run_id,
                records_extracted=records_extracted,
                records_inserted=records_inserted,
                finished_at=datetime.now(
                    UTC
                ),
            )

    except Exception as exc:
        with engine.begin() as connection:
            mark_ingestion_failed(
                connection,
                ingestion_run_id=ingestion_run_id,
                records_extracted=records_extracted,
                error_message=(
                    f"{type(exc).__name__}: {exc}"
                ),
                finished_at=datetime.now(
                    UTC
                ),
            )

        raise

    return ScheduleIngestionResult(
        ingestion_run_id=ingestion_run_id,
        source_id=source_id,
        records_extracted=records_extracted,
        records_inserted=records_inserted,
    )