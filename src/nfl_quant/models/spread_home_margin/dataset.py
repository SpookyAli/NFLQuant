"""Read only the labeled game matrix and expose the logical 120-predictor contract."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from numbers import Real
from typing import Any

import numpy as np
from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MATRIX_STORAGE_NAMES,
    MODEL_FEATURE_COLUMNS,
)
from nfl_quant.models.spread_home_margin.definitions import SPREAD_TARGET

DATA_FIELDS = (
    "game_id",
    "season",
    "season_phase",
    "week",
    "kickoff_at",
    "home_team_id",
    "away_team_id",
    "source_fingerprint",
    "matrix_version",
    "game_status",
    *MODEL_FEATURE_COLUMNS,
    SPREAD_TARGET,
)
# Short aliases avoid PostgreSQL's limit on both physical identifiers and SELECT aliases.
LOAD_TRAINING_SQL = text(f"""
    SELECT {
    ", ".join(
        f"m.{MATRIX_STORAGE_NAMES.get(field, field)} AS c{index}"
        for index, field in enumerate(DATA_FIELDS)
    )
}
    FROM models.game_feature_matrix AS m
    WHERE m.matrix_version = :matrix_version AND m.season IN :seasons
        AND m.game_status = 'final' AND m.target_home_margin IS NOT NULL
    ORDER BY m.kickoff_at, m.game_id
""").bindparams(bindparam("seasons", expanding=True))


def load_training_rows(connection: Connection, seasons: Sequence[int]) -> list[dict[str, Any]]:
    """Read labeled rows only; never read the totals target or another source table."""

    rows = (
        connection.execute(
            LOAD_TRAINING_SQL,
            {
                "matrix_version": GAME_MODEL_MATRIX_VERSION,
                "seasons": list(seasons),
            },
        )
        .mappings()
        .all()
    )
    return [{field: row[f"c{index}"] for index, field in enumerate(DATA_FIELDS)} for row in rows]


def feature_array(rows: Sequence[Mapping[str, Any]]) -> np.ndarray:
    """Convert exactly the public predictor columns, allowing None/NaN but not infinity."""

    values = np.empty((len(rows), len(MODEL_FEATURE_COLUMNS)), dtype=np.float64)
    for index, row in enumerate(rows):
        if row.get("matrix_version", GAME_MODEL_MATRIX_VERSION) != GAME_MODEL_MATRIX_VERSION:
            raise ValueError("Input matrix version does not match the model contract.")
        for column_index, column in enumerate(MODEL_FEATURE_COLUMNS):
            if column not in row:
                raise ValueError(f"Row {index}: missing logical predictor {column}.")
            value = row[column]
            if value is None:
                value = np.nan
            elif not isinstance(value, (Real, np.bool_)):
                raise ValueError(f"Row {index}: non-numeric predictor {column}: {value!r}")
            try:
                value = float(value)
            except (OverflowError, ValueError) as exc:
                raise ValueError(f"Row {index}: invalid predictor {column}.") from exc
            if np.isinf(value):
                raise ValueError(f"Row {index}: infinite predictor {column}.")
            values[index, column_index] = value
    return values


def target_array(rows: Sequence[Mapping[str, Any]]) -> np.ndarray:
    """Require finite numeric home-margin labels, rejecting boolean labels."""

    targets = []
    for row in rows:
        value = row[SPREAD_TARGET]
        if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
            raise ValueError(f"Game {row['game_id']}: invalid {SPREAD_TARGET}.")
        if not np.isfinite(value):
            raise ValueError(f"Game {row['game_id']}: non-finite {SPREAD_TARGET}.")
        targets.append(float(value))
    return np.asarray(targets, dtype=np.float64)


def prepare_training_rows(
    rows: Sequence[Mapping[str, Any]], seasons: Sequence[int]
) -> list[Mapping[str, Any]]:
    """Filter labeled finals and sort; validate identities, times, features, and targets."""

    selected = [
        row
        for row in rows
        if row["season"] in seasons
        and row["matrix_version"] == GAME_MODEL_MATRIX_VERSION
        and row["game_status"] == "final"
        and row[SPREAD_TARGET] is not None
    ]
    seen = set()
    for row in selected:
        if row["game_id"] in seen:
            raise ValueError(f"Duplicate training game {row['game_id']}.")
        seen.add(row["game_id"])
        kickoff = row["kickoff_at"]
        if not isinstance(kickoff, datetime) or kickoff.utcoffset() is None:
            raise ValueError(f"Game {row['game_id']}: kickoff must be timezone-aware.")
    selected.sort(key=lambda row: (row["kickoff_at"], row["game_id"]))
    feature_array(selected)
    target_array(selected)
    return selected


def training_data_fingerprint(rows: Sequence[Mapping[str, Any]]) -> str:
    """Hash ordered canonical game IDs, upstream semantic hashes, and home-margin labels."""

    ordered = sorted(rows, key=lambda row: (row["kickoff_at"], row["game_id"]))
    representation = [
        [row["game_id"], row["source_fingerprint"], float(row[SPREAD_TARGET])] for row in ordered
    ]
    return hashlib.sha256(
        json.dumps(
            representation, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        ).encode("utf-8")
    ).hexdigest()
