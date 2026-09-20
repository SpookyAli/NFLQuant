"""Frozen, per-partition injury schemas; raw strings are never canonicalized here."""

import re
from datetime import UTC

import polars as pl

from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.ingestion.nflverse.depth_chart_contract import integer

TEXT_FIELDS = (
    "gsis_id",
    "position",
    "full_name",
    "first_name",
    "last_name",
    "report_primary_injury",
    "report_secondary_injury",
    "report_status",
    "practice_primary_injury",
    "practice_secondary_injury",
    "practice_status",
)
SOURCE_FIELDS = (
    "season",
    "season_type",
    "game_type",
    "team",
    "week",
    *TEXT_FIELDS,
    "date_modified",
)


def schema_era(season):
    if season < 2018:
        raise ValueError("Injury V1 supports seasons 2018 onward")
    return "2018_2020" if season <= 2020 else "2021_2024" if season <= 2024 else "2025_plus"


def expected_schema(season):
    schema_era(season)
    numeric = pl.Float64 if season <= 2020 else pl.Int32
    result = {"season": numeric}
    if season >= 2025:
        result["season_type"] = pl.String
    result.update(game_type=pl.String, team=pl.String, week=numeric)
    result.update(dict.fromkeys(TEXT_FIELDS, pl.String))
    if season <= 2024:
        result["date_modified"] = pl.Datetime("us", "UTC")
    return result


def validate_schema(frame, season):
    expected = expected_schema(season)
    if list(frame.schema.items()) != list(expected.items()):
        raise ValueError(
            f"Incompatible injury schema for {season}: {frame.schema}; want {expected}"
        )


def aware(value):
    if value is None or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Injury clocks must be timezone-aware")
    return value.astimezone(UTC)


def semantic_hash(row):
    values = {k: row.get(k) for k in SOURCE_FIELDS}
    if values["date_modified"] is not None:
        values["date_modified"] = aware(values["date_modified"])
    return build_source_record_hash(
        {
            "source_partition_season": row["source_partition_season"],
            "source_schema_era": row["source_schema_era"],
            **values,
        }
    )


def validate_record(row):
    season = row["source_partition_season"]
    if row["source_schema_era"] != schema_era(season):
        raise ValueError("Raw injury era mismatch")
    if (season <= 2024 and row["season_type"] is not None) or (
        season >= 2025 and row["date_modified"] is not None
    ):
        raise ValueError("Raw injury temporal schema mismatch")
    adapted = adapt_injury(
        {k: row[k] for k in expected_schema(season)},
        season=season,
        observed_at=row["first_observed_at"],
    )
    if adapted["source_record_hash"] != row["source_record_hash"]:
        raise ValueError("Raw injury fingerprint mismatch")


def adapt_injury(payload, *, season, observed_at):
    if set(payload) != set(expected_schema(season)):
        raise ValueError("Incompatible injury record fields")
    result = {k: payload.get(k) for k in SOURCE_FIELDS}
    result.update(season=integer(payload["season"]), week=integer(payload["week"]))
    if result["season"] != season or result["week"] is None or result["week"] < 1:
        raise ValueError("Invalid injury season/week")
    if not result["team"] or result["team"] != result["team"].strip():
        raise ValueError("Invalid injury team")
    if not re.fullmatch(r"00-\d{7}", result["gsis_id"] or ""):
        raise ValueError("A valid GSIS ID is required; names cannot resolve identity")
    if result["game_type"] not in {"REG", "WC", "DIV", "CON", "SB"}:
        raise ValueError("Unknown injury game_type")
    if season >= 2025:
        phase = "REG" if result["game_type"] == "REG" else "POST"
        if result["season_type"] != phase:
            raise ValueError("Invalid injury season_type/game_type agreement")
    else:
        result["date_modified"] = aware(result["date_modified"])
    result.update(source_partition_season=season, source_schema_era=schema_era(season))
    result["source_record_hash"] = semantic_hash(result)
    result["first_observed_at"] = aware(observed_at)
    return result
