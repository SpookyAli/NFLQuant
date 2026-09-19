"""NFLverse play-by-play extraction, adaptation, and ingestion."""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import nflreadpy as nfl
import polars as pl
from sqlalchemy.engine import Engine

from nfl_quant.ingestion.hashing import (
    build_source_record_hash,
    normalize_json_value,
)
from nfl_quant.ingestion.nflverse.pbp_repository import (
    count_pbp_records_for_run,
    insert_pbp_records,
)
from nfl_quant.ingestion.nflverse.repository import (
    create_ingestion_run,
    ensure_nflverse_source,
    mark_ingestion_failed,
    mark_ingestion_succeeded,
)

DEFAULT_BATCH_SIZE = 1000


REQUIRED_SOURCE_COLUMNS = {
    "play_id",
    "game_id",
    "old_game_id",
    "season",
    "season_type",
    "week",
    "home_team",
    "away_team",
    "posteam",
    "defteam",
    "drive",
    "qtr",
    "down",
    "time",
    "ydstogo",
    "yardline_100",
    "desc",
    "play_type",
    "yards_gained",
    "shotgun",
    "no_huddle",
    "qb_dropback",
    "qb_scramble",
    "pass_length",
    "pass_location",
    "air_yards",
    "yards_after_catch",
    "run_location",
    "run_gap",
    "score_differential",
    "ep",
    "epa",
    "wp",
    "wpa",
}


@dataclass(frozen=True, slots=True)
class PbpIngestionResult:
    """Summary of one PBP ingestion run."""

    ingestion_run_id: int
    source_id: int
    records_extracted: int
    records_inserted: int

    @property
    def records_skipped(self) -> int:
        """Return source records already present in raw storage."""

        return (
            self.records_extracted
            - self.records_inserted
        )


def _normalize_seasons(
    seasons: Sequence[int],
) -> tuple[int, ...]:
    normalized = tuple(
        sorted(
            {
                int(season)
                for season in seasons
            }
        )
    )

    if not normalized:
        raise ValueError(
            "At least one season is required."
        )

    return normalized


def _required_text(
    value: Any,
    *,
    field: str,
) -> str:
    if value is None:
        raise ValueError(
            f"NFLverse PBP record is missing {field}."
        )

    text_value = str(value)

    if not text_value:
        raise ValueError(
            f"NFLverse PBP record is missing {field}."
        )

    return text_value


def _optional_text(
    value: Any,
) -> str | None:
    if value is None:
        return None

    return str(value)


def _required_integral(
    value: Any,
    *,
    field: str,
) -> int:
    if value is None:
        raise ValueError(
            f"NFLverse PBP record is missing {field}."
        )

    numeric = float(value)

    if not numeric.is_integer():
        raise ValueError(
            f"NFLverse PBP {field} is not integer-valued: {value}"
        )

    return int(numeric)


def _optional_integral(
    value: Any,
    *,
    field: str,
) -> int | None:
    if value is None:
        return None

    numeric = float(value)

    if not numeric.is_integer():
        raise ValueError(
            f"NFLverse PBP {field} is not integer-valued: {value}"
        )

    return int(numeric)


def _optional_float(
    value: Any,
) -> float | None:
    if value is None:
        return None

    return float(value)


def load_pbp_season(
    season: int,
) -> pl.DataFrame:
    """Load and validate one NFLverse PBP season."""

    pbp = nfl.load_pbp(
        [int(season)]
    )

    missing_columns = (
        REQUIRED_SOURCE_COLUMNS
        - set(pbp.columns)
    )

    if missing_columns:
        missing = ", ".join(
            sorted(missing_columns)
        )

        raise ValueError(
            "NFLverse PBP dataset is missing required columns: "
            f"{missing}"
        )

    return pbp


def iter_pbp_payload_batches(
    pbp: pl.DataFrame,
    *,
    batch_size: int,
) -> Iterator[list[dict[str, Any]]]:
    """Yield small Python payload batches from a PBP DataFrame."""

    if batch_size <= 0:
        raise ValueError(
            "batch_size must be greater than zero."
        )

    for batch in pbp.iter_slices(
        n_rows=batch_size
    ):
        yield batch.to_dicts()


def adapt_pbp_payload(
    payload: Mapping[str, Any],
    *,
    observed_at: datetime,
) -> dict[str, Any]:
    """Map one NFLverse PBP record to the raw database contract."""

    if observed_at.tzinfo is None:
        raise ValueError(
            "observed_at must be timezone-aware."
        )

    source_game_id = _required_text(
        payload.get("game_id"),
        field="game_id",
    )

    source_play_id = _required_integral(
        payload.get("play_id"),
        field="play_id",
    )

    normalized_payload = normalize_json_value(
        payload
    )

    return {
        "source_game_id": source_game_id,
        "source_play_id": source_play_id,
        "source_drive": _optional_integral(
            payload.get("drive"),
            field="drive",
        ),
        "old_game_id": _optional_text(
            payload.get("old_game_id")
        ),
        "season": _required_integral(
            payload.get("season"),
            field="season",
        ),
        "season_type": _required_text(
            payload.get("season_type"),
            field="season_type",
        ),
        "week": _required_integral(
            payload.get("week"),
            field="week",
        ),
        "home_team": _optional_text(
            payload.get("home_team")
        ),
        "away_team": _optional_text(
            payload.get("away_team")
        ),
        "posteam": _optional_text(
            payload.get("posteam")
        ),
        "defteam": _optional_text(
            payload.get("defteam")
        ),
        "qtr": _optional_integral(
            payload.get("qtr"),
            field="qtr",
        ),
        "down": _optional_integral(
            payload.get("down"),
            field="down",
        ),
        "game_clock": _optional_text(
            payload.get("time")
        ),
        "ydstogo": _optional_float(
            payload.get("ydstogo")
        ),
        "yardline_100": _optional_float(
            payload.get("yardline_100")
        ),
        "description": _optional_text(
            payload.get("desc")
        ),
        "play_type": _optional_text(
            payload.get("play_type")
        ),
        "yards_gained": _optional_float(
            payload.get("yards_gained")
        ),
        "shotgun": _optional_integral(
            payload.get("shotgun"),
            field="shotgun",
        ),
        "no_huddle": _optional_integral(
            payload.get("no_huddle"),
            field="no_huddle",
        ),
        "qb_dropback": _optional_integral(
            payload.get("qb_dropback"),
            field="qb_dropback",
        ),
        "qb_scramble": _optional_integral(
            payload.get("qb_scramble"),
            field="qb_scramble",
        ),
        "pass_length": _optional_text(
            payload.get("pass_length")
        ),
        "pass_location": _optional_text(
            payload.get("pass_location")
        ),
        "air_yards": _optional_float(
            payload.get("air_yards")
        ),
        "yards_after_catch": _optional_float(
            payload.get("yards_after_catch")
        ),
        "run_location": _optional_text(
            payload.get("run_location")
        ),
        "run_gap": _optional_text(
            payload.get("run_gap")
        ),
        "score_differential": _optional_float(
            payload.get("score_differential")
        ),
        "ep": _optional_float(
            payload.get("ep")
        ),
        "epa": _optional_float(
            payload.get("epa")
        ),
        "wp": _optional_float(
            payload.get("wp")
        ),
        "wpa": _optional_float(
            payload.get("wpa")
        ),
        "observed_at": observed_at,
        "source_record_hash": build_source_record_hash(
            payload
        ),
        "raw_payload": normalized_payload,
    }


def ingest_pbp(
    engine: Engine,
    seasons: Sequence[int],
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> PbpIngestionResult:
    """Ingest NFLverse PBP into versioned raw storage."""

    normalized_seasons = _normalize_seasons(
        seasons
    )

    if batch_size <= 0:
        raise ValueError(
            "batch_size must be greater than zero."
        )

    started_at = datetime.now(UTC)

    with engine.begin() as connection:
        source_id = ensure_nflverse_source(
            connection
        )

        ingestion_run_id = create_ingestion_run(
            connection,
            source_id=source_id,
            dataset_name="pbp",
            seasons=normalized_seasons,
            started_at=started_at,
        )

    records_extracted = 0

    try:
        for season in normalized_seasons:
            pbp = load_pbp_season(
                season
            )

            records_extracted += pbp.height

            observed_at = datetime.now(UTC)

            for payload_batch in iter_pbp_payload_batches(
                pbp,
                batch_size=batch_size,
            ):
                records = [
                    adapt_pbp_payload(
                        payload,
                        observed_at=observed_at,
                    )
                    for payload in payload_batch
                ]

                with engine.begin() as connection:
                    insert_pbp_records(
                        connection,
                        source_id=source_id,
                        ingestion_run_id=ingestion_run_id,
                        records=records,
                    )

        with engine.begin() as connection:
            records_inserted = (
                count_pbp_records_for_run(
                    connection,
                    ingestion_run_id=ingestion_run_id,
                )
            )

            mark_ingestion_succeeded(
                connection,
                ingestion_run_id=ingestion_run_id,
                records_extracted=records_extracted,
                records_inserted=records_inserted,
                finished_at=datetime.now(UTC),
            )

    except Exception as exc:
        with engine.begin() as connection:
            records_inserted = (
                count_pbp_records_for_run(
                    connection,
                    ingestion_run_id=ingestion_run_id,
                )
            )

            mark_ingestion_failed(
                connection,
                ingestion_run_id=ingestion_run_id,
                records_extracted=records_extracted,
                records_inserted=records_inserted,
                error_message=(
                    f"{type(exc).__name__}: {exc}"
                ),
                finished_at=datetime.now(UTC),
            )

        raise

    return PbpIngestionResult(
        ingestion_run_id=ingestion_run_id,
        source_id=source_id,
        records_extracted=records_extracted,
        records_inserted=records_inserted,
    )