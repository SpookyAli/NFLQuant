"""Persistence operations for NFLverse play-by-play ingestion."""

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from nfl_quant.ingestion.hashing import canonical_json

INSERT_PBP_SQL = text(
    """
    INSERT INTO raw.nflverse_pbp (
        ingestion_run_id,
        source_id,
        source_game_id,
        source_play_id,
        source_drive,
        old_game_id,
        season,
        season_type,
        week,
        home_team,
        away_team,
        posteam,
        defteam,
        qtr,
        down,
        game_clock,
        ydstogo,
        yardline_100,
        description,
        play_type,
        yards_gained,
        shotgun,
        no_huddle,
        qb_dropback,
        qb_scramble,
        pass_length,
        pass_location,
        air_yards,
        yards_after_catch,
        run_location,
        run_gap,
        score_differential,
        ep,
        epa,
        wp,
        wpa,
        observed_at,
        source_record_hash,
        raw_payload
    )
    VALUES (
        :ingestion_run_id,
        :source_id,
        :source_game_id,
        :source_play_id,
        :source_drive,
        :old_game_id,
        :season,
        :season_type,
        :week,
        :home_team,
        :away_team,
        :posteam,
        :defteam,
        :qtr,
        :down,
        :game_clock,
        :ydstogo,
        :yardline_100,
        :description,
        :play_type,
        :yards_gained,
        :shotgun,
        :no_huddle,
        :qb_dropback,
        :qb_scramble,
        :pass_length,
        :pass_location,
        :air_yards,
        :yards_after_catch,
        :run_location,
        :run_gap,
        :score_differential,
        :ep,
        :epa,
        :wp,
        :wpa,
        :observed_at,
        :source_record_hash,
        CAST(:raw_payload AS jsonb)
    )
    ON CONFLICT (
        source_id,
        source_game_id,
        source_play_id,
        source_record_hash
    )
    DO NOTHING
    """
)


COUNT_PBP_RUN_SQL = text(
    """
    SELECT COUNT(*)
    FROM raw.nflverse_pbp
    WHERE ingestion_run_id = :ingestion_run_id
    """
)


def insert_pbp_records(
    connection: Connection,
    *,
    source_id: int,
    ingestion_run_id: int,
    records: Sequence[Mapping[str, Any]],
) -> None:
    """Insert one batch of versioned raw PBP records."""

    if not records:
        return

    parameters: list[dict[str, Any]] = []

    for record in records:
        row = dict(record)
        row["source_id"] = source_id
        row["ingestion_run_id"] = ingestion_run_id
        row["raw_payload"] = canonical_json(
            record["raw_payload"]
        )

        parameters.append(row)

    connection.execute(
        INSERT_PBP_SQL,
        parameters,
    )


def count_pbp_records_for_run(
    connection: Connection,
    *,
    ingestion_run_id: int,
) -> int:
    """Return the number of rows inserted by one PBP ingestion run."""

    return int(
        connection.execute(
            COUNT_PBP_RUN_SQL,
            {
                "ingestion_run_id": ingestion_run_id,
            },
        ).scalar_one()
    )