"""Separate depth-chart era contracts and semantic scalar normalization."""

from datetime import UTC, datetime
from decimal import Decimal
from math import isfinite

from nfl_quant.ingestion.hashing import build_source_record_hash, normalize_json_value

WEEKLY_FIELDS = (
    "season",
    "club_code",
    "week",
    "game_type",
    "depth_team",
    "formation",
    "gsis_id",
    "position",
    "depth_position",
    "full_name",
)
SNAPSHOT_FIELDS = (
    "team",
    "player_name",
    "espn_id",
    "gsis_id",
    "pos_grp_id",
    "pos_grp",
    "pos_id",
    "pos_name",
    "pos_abb",
    "pos_slot",
    "pos_rank",
)


def scalar_text(value):
    """Normalize nulls and numeric ID/rank scalars without using names as identity."""
    if value is None or (isinstance(value, float) and not isfinite(value)):
        return None
    if isinstance(value, (int, float, Decimal)):
        return str(int(value)) if value == int(value) else str(value)
    return str(value).strip() or None


def integer(value):
    value = scalar_text(value)
    if value is None:
        return None
    numeric = Decimal(value)
    if not numeric.is_finite() or numeric != int(numeric):
        raise ValueError(f"Expected integral source value: {value}")
    return int(numeric)


def utc_timestamp(value):
    """nflverse dt's unzoned UTC clock is interpreted as UTC, never local time."""
    stamp = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return stamp.astimezone(UTC)


def adapt_depth_chart(payload, *, source_partition_season, observed_at):
    """Keep original payload, but hash normalized semantic content and partition."""
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("observed_at must be timezone-aware")
    season = integer(source_partition_season)
    fields = WEEKLY_FIELDS if season <= 2024 else SNAPSHOT_FIELDS
    required = set(fields) | ({"dt"} if season >= 2025 else set())
    if required - payload.keys():
        raise ValueError(f"Missing depth-chart columns: {sorted(required - payload.keys())}")
    result = {field: scalar_text(payload[field]) for field in fields}
    for field in ("season", "week") if season <= 2024 else ("pos_slot", "pos_rank"):
        result[field] = integer(payload[field])
    result["source_partition_season"] = season
    if season <= 2024:
        # Not required by the legacy schema, but link both IDs if a revision supplies it.
        result["espn_id"] = scalar_text(payload.get("espn_id"))
        if result["season"] != season or not result["club_code"]:
            raise ValueError("Legacy season/team do not identify the source partition")
        result["depth_team"] = scalar_text(integer(payload["depth_team"]))
    else:
        result["snapshot_at"] = utc_timestamp(payload["dt"])
        if not result["team"]:
            raise ValueError("Snapshot team is required")
    # Include extra descriptive source fields too; no ingestion clocks enter this hash.
    semantic = normalize_json_value(dict(payload))
    semantic.update(result)
    if season >= 2025:
        semantic["dt"] = result["snapshot_at"]
    result.update(
        source_record_hash=build_source_record_hash(semantic),
        raw_payload=normalize_json_value(dict(payload)),
        observed_at=observed_at.astimezone(UTC),
    )
    return result
