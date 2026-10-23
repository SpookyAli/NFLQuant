"""Strict L0 player-stat source validation; preserve anonymous rows and lateral scoring."""

from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from math import isfinite
from numbers import Integral, Real

import numpy as np
import polars as pl

from nfl_quant.ingestion.hashing import build_source_record_hash, normalize_json_value

STATS = (
    "targets",
    "receptions",
    "receiving_yards",
    "receiving_tds",
    "carries",
    "rushing_yards",
    "rushing_tds",
)
TEXT = ("season_type", "game_id", "team", "player_id")
REQUIRED = ("player_id", "season", "season_type", "week", "game_id", "team", *STATS)


def integer(value, name, minimum, maximum):
    if (
        isinstance(value, (bool, np.bool_))
        or not isinstance(value, Integral)
        or not minimum <= value <= maximum
    ):
        raise ValueError(f"{name} must be an integer in [{minimum}, {maximum}]")
    return int(value)


def aware(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Observation time must be timezone-aware")
    return value.astimezone(UTC)


def _normalize(value):
    # Polars normally supplies Python scalars; direct pure-adapter callers may use NumPy.
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, (Real, Decimal)) and not isinstance(value, (bool, Integral)):
        if not isfinite(value):
            raise ValueError("Non-finite source value")
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise ValueError("Source field names must be strings")
        return {key: _normalize(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize(item) for item in value]
    return normalize_json_value(value)


def validate_schema(frame):
    """Validate required projections and report other fields neutrally.

    REQUIRED is not a complete source-schema baseline: audited weekly snapshots
    have approximately 150 columns. Additional fields alone do not imply drift.
    """
    if not isinstance(frame, pl.DataFrame) or frame.height == 0:
        raise ValueError("Expected a nonempty player-stat source partition")
    schema = frame.schema
    if not set(REQUIRED) <= set(schema):
        raise ValueError(f"Missing required fields: {sorted(set(REQUIRED) - set(schema))}")
    for name in REQUIRED:
        dtype = schema[name]
        valid = (
            (dtype == pl.String or (name == "player_id" and dtype == pl.Null))
            if name in TEXT
            else dtype.is_integer()
        )
        if not valid:
            raise ValueError(f"Incompatible required type for {name}: {dtype}")
    return tuple(sorted(set(schema) - set(REQUIRED)))


def semantic_hash(payload, season):
    """Full normalized source payload plus partition; no generated ingestion metadata."""
    return build_source_record_hash({"source_partition_season": season, "raw_payload": payload})


def adapt_player_stats(payload, *, source_partition_season, observed_at):
    if not isinstance(payload, Mapping) or not set(REQUIRED) <= set(payload):
        raise ValueError("Missing required player-stat fields")
    season = integer(source_partition_season, "partition season", 1920, 32767)
    row = _normalize(payload)
    if integer(row["season"], "season", 1920, 32767) != season:
        raise ValueError("Source season disagrees with partition")
    week = integer(row["week"], "week", 1, 32767)
    for name in TEXT:
        value = row[name]
        if name == "player_id" and value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be nonblank source text")
    stats = {
        name: integer(row[name], name, -2147483648 if name.endswith("yards") else 0, 2147483647)
        for name in STATS
    }
    return dict(
        source_partition_season=season,
        season=season,
        week=week,
        season_type=row["season_type"],
        source_game_id=row["game_id"],
        source_player_id=row["player_id"],
        source_team=row["team"],
        **stats,
        raw_payload=row,
        source_record_hash=semantic_hash(row, season),
        first_observed_at=aware(observed_at),
    )


def adapt_snapshot(frame, *, season, observed_at):
    """Validate the entire snapshot before persistence; duplicate NULL identities also fail."""
    extras = validate_schema(frame)
    records, seen = [], set()
    for payload in frame.to_dicts():
        record = adapt_player_stats(
            payload, source_partition_season=season, observed_at=observed_at
        )
        identity = (record["source_game_id"], record["source_player_id"])
        if identity in seen:
            raise ValueError(f"Duplicate player/game source identity: {identity}")
        seen.add(identity)
        records.append(record)
    records.sort(
        key=lambda r: (
            r["source_game_id"],
            r["source_player_id"] is not None,
            r["source_player_id"] or "",
        )
    )
    return records, extras
