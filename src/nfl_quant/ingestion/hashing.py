"""Stable hashing utilities for source records."""

import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time
from decimal import Decimal
from hashlib import sha256
from typing import Any


def normalize_json_value(value: Any) -> Any:
    """Convert supported Python values into deterministic JSON-safe values."""

    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, (datetime, date, time)):
        return value.isoformat()

    if isinstance(value, Mapping):
        return {
            str(key): normalize_json_value(item)
            for key, item in value.items()
        }

    if isinstance(value, Sequence) and not isinstance(
        value,
        (str, bytes, bytearray),
    ):
        return [
            normalize_json_value(item)
            for item in value
        ]

    raise TypeError(
        f"Unsupported value for canonical JSON: {type(value).__name__}"
    )


def canonical_json(payload: Mapping[str, Any]) -> str:
    """Serialize a mapping deterministically for storage and hashing."""

    normalized = normalize_json_value(payload)

    return json.dumps(
        normalized,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def build_source_record_hash(payload: Mapping[str, Any]) -> str:
    """Build a SHA-256 hash from a canonical source payload."""

    serialized = canonical_json(payload)

    return sha256(serialized.encode("utf-8")).hexdigest()