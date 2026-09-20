"""Frozen schema, raw preservation, domain and hash regression tests."""

from datetime import timedelta, timezone

import polars as pl
import pytest

from nfl_quant.features.player_game_availability.contract import status
from nfl_quant.ingestion.nflverse.injury_contract import (
    adapt_injury,
    expected_schema,
    semantic_hash,
    validate_record,
    validate_schema,
)


@pytest.mark.parametrize("season", [2018, 2020, 2021, 2024, 2025, 2026])
def test_exact_schemas(season, corpus):
    raw = corpus(season)[1][0]
    schema = expected_schema(season)
    payload = {k: raw[k] for k in schema}
    frame = pl.DataFrame([payload], schema=schema)
    validate_schema(frame, season)
    validate_record(raw)
    for incorrect in (
        frame.with_columns(pl.lit("new").alias("extra")),
        frame.drop("full_name"),
        frame.with_columns(pl.col("week").cast(pl.Int64)),
    ):
        with pytest.raises(ValueError, match="schema"):
            validate_schema(incorrect, season)


def test_mixed_schema_rejected(corpus):
    frames = [
        pl.DataFrame(
            [{k: corpus(y)[1][0][k] for k in expected_schema(y)}], schema=expected_schema(y)
        )
        for y in (2020, 2025)
    ]
    with pytest.raises(ValueError):
        validate_schema(pl.concat(frames, how="diagonal_relaxed"), 2020)


def test_raw_strings_and_hash_clocks(corpus):
    row = corpus(report="\n    ")[1][0]
    assert row["report_status"] == "\n    "
    assert semantic_hash(row) == row["source_record_hash"]
    changed_clock = dict(row, first_observed_at=row["first_observed_at"] + timedelta(days=10))
    assert semantic_hash(changed_clock) == row["source_record_hash"]
    for key, value in (
        ("report_status", "Out"),
        ("full_name", "Different"),
        ("date_modified", row["date_modified"] + timedelta(seconds=1)),
    ):
        assert semantic_hash(dict(row, **{key: value})) != row["source_record_hash"]
    offset = dict(row, date_modified=row["date_modified"].astimezone(timezone(timedelta(hours=-6))))
    assert semantic_hash(offset) == row["source_record_hash"]


@pytest.mark.parametrize(
    "value, expected",
    [
        ("Out", "out"),
        ("Questionable", "questionable"),
        ("Doubtful", "doubtful"),
        ("Note", "note"),
        (" \n ", None),
        (None, None),
    ],
)
def test_report_normalization(value, expected):
    assert status(value) == expected


@pytest.mark.parametrize(
    "value, expected",
    [
        ("Did Not Participate In Practice", "did_not_participate"),
        ("Limited Participation in Practice", "limited"),
        ("Full Participation in Practice", "full"),
        ("Note", "note"),
        ("\n    ", None),
    ],
)
def test_practice_normalization(value, expected):
    assert status(value, practice=True) == expected


@pytest.mark.parametrize("practice", [True, False])
def test_unknown_status_fails(practice):
    with pytest.raises(ValueError, match="Unknown injury status"):
        status("brand new status", practice=practice)


@pytest.mark.parametrize(
    "field,value",
    [
        ("gsis_id", None),
        ("gsis_id", "by-name"),
        ("week", 1.5),
        ("season", 2023),
        ("game_type", "NEW"),
        ("team", ""),
    ],
)
def test_invalid_source_values_fail(field, value, corpus):
    raw = corpus()[1][0]
    payload = {k: raw[k] for k in expected_schema(2024)}
    payload[field] = value
    with pytest.raises(ValueError):
        adapt_injury(payload, season=2024, observed_at=raw["first_observed_at"])


def test_naive_clock_and_modern_phase_rejected(corpus):
    raw = corpus()[1][0]
    payload = {k: raw[k] for k in expected_schema(2024)}
    payload["date_modified"] = raw["date_modified"].replace(tzinfo=None)
    with pytest.raises(ValueError, match="timezone"):
        adapt_injury(payload, season=2024, observed_at=raw["first_observed_at"])
    raw = corpus(2025)[1][0]
    payload = {k: raw[k] for k in expected_schema(2025)}
    payload["season_type"] = "POST"
    with pytest.raises(ValueError, match="season_type"):
        adapt_injury(payload, season=2025, observed_at=raw["first_observed_at"])
