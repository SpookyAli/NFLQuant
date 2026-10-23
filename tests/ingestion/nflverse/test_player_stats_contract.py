"""Strict source fields, complete semantic hashes, and audited exceptional rows."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import polars as pl
import pytest

from nfl_quant.ingestion.hashing import build_source_record_hash, canonical_json
from nfl_quant.ingestion.nflverse import player_stats_contract as c

NOW = datetime(2026, 10, 23, tzinfo=UTC)


def payload(**changes):
    result = dict(
        player_id="00-1",
        season=2024,
        season_type="REG",
        week=1,
        game_id="2024_01_A_B",
        team="A",
        targets=0,
        receptions=0,
        receiving_yards=12,
        receiving_tds=1,
        carries=2,
        rushing_yards=-3,
        rushing_tds=0,
        extra_stat=3.5,
        details={"nullable": None},
    )
    result.update(changes)
    return result


def adapt(row=None, season=2024, now=NOW):
    return c.adapt_player_stats(
        payload() if row is None else row, source_partition_season=season, observed_at=now
    )


def test_full_payload_null_identity_lateral_and_signed_yards():
    row = payload(player_id=None, receiving_yards=-4)
    record = adapt(row)
    assert record["source_player_id"] is None
    assert record["raw_payload"] == row
    assert record["receiving_yards"] == -4 and record["rushing_yards"] == -3
    assert adapt()["receiving_tds"] > adapt()["receptions"]


@pytest.mark.parametrize("field", c.REQUIRED)
def test_required_fields(field):
    row = payload()
    del row[field]
    with pytest.raises(ValueError):
        adapt(row)
    with pytest.raises(ValueError):
        c.validate_schema(pl.DataFrame([row]))


@pytest.mark.parametrize("field", c.STATS)
@pytest.mark.parametrize("bad", [None, True, 1.0, "1", float("nan"), float("inf"), 2147483648])
def test_invalid_statistics(field, bad):
    with pytest.raises(ValueError):
        adapt(payload(**{field: bad}))


@pytest.mark.parametrize(
    "field", ["targets", "receptions", "receiving_tds", "carries", "rushing_tds"]
)
def test_negative_counts(field):
    with pytest.raises(ValueError):
        adapt(payload(**{field: -1}))


@pytest.mark.parametrize(
    "changes",
    [
        {"season": 2025},
        {"season": True},
        {"week": 0},
        {"week": 1.0},
        {"week": 32768},
        {"game_id": " "},
        {"team": None},
        {"season_type": ""},
        {"player_id": ""},
    ],
)
def test_invalid_identity(changes):
    with pytest.raises(ValueError):
        adapt(payload(**changes))


def test_hash_full_payload_clock_independent_partition_sensitive():
    first = adapt()
    later = adapt(now=NOW + timedelta(days=1))
    assert first["source_record_hash"] == later["source_record_hash"]
    assert first["source_record_hash"] == build_source_record_hash(
        {"source_partition_season": 2024, "raw_payload": first["raw_payload"]}
    )
    assert canonical_json(first["raw_payload"]) == canonical_json(payload())
    assert adapt(payload(extra_stat=4))["source_record_hash"] != first["source_record_hash"]
    assert c.semantic_hash(first["raw_payload"], 2025) != first["source_record_hash"]
    assert (
        adapt(payload(season=2025), season=2025)["source_record_hash"]
        != first["source_record_hash"]
    )


@pytest.mark.parametrize(
    "value", [float("nan"), float("inf"), Decimal("NaN"), [1, float("inf")], {"x": float("nan")}]
)
def test_nonfinite_extra_rejected(value):
    with pytest.raises(ValueError):
        adapt(payload(extra_stat=value))


def test_numpy_scalars_and_aware_clock():
    assert adapt(payload(targets=np.int64(2)))["targets"] == 2
    with pytest.raises(ValueError):
        adapt(now=NOW.replace(tzinfo=None))


def test_snapshot_additional_fields_and_duplicate_anonymous():
    frame = pl.DataFrame([payload(player_id=None)])
    records, extras = c.adapt_snapshot(frame, season=2024, observed_at=NOW)
    assert len(records) == 1 and "extra_stat" in extras
    with pytest.raises(ValueError, match="Duplicate"):
        c.adapt_snapshot(pl.concat([frame, frame]), season=2024, observed_at=NOW)
    with pytest.raises(ValueError):
        c.validate_schema(frame.with_columns(pl.col("targets").cast(pl.Float64)))
    with pytest.raises(ValueError):
        c.validate_schema(frame.head(0))


def test_conflicting_identity_and_sorting():
    with pytest.raises(ValueError, match="Duplicate"):
        c.adapt_snapshot(
            pl.DataFrame([payload(), payload(targets=3)]), season=2024, observed_at=NOW
        )
    records, _ = c.adapt_snapshot(
        pl.DataFrame([payload(player_id="z"), payload(player_id="a")]), season=2024, observed_at=NOW
    )
    assert [r["source_player_id"] for r in records] == ["a", "z"]
