"""Narrow compatibility for audited JSONB racr signed-zero representation loss."""

import copy
from math import copysign

import pytest

from nfl_quant.core.players.synchronization.source import verify_player_stats_raw
from nfl_quant.ingestion.nflverse.player_stats_contract import adapt_player_stats

from .conftest import A, B, Engine, data, plan_for, raw


def signed_row(value=-0.0, recovered=False):
    row = raw()
    row.update(
        adapt_player_stats(
            dict(row["raw_payload"], racr=value),
            source_partition_season=2024,
            observed_at=row["first_observed_at"],
        )
    )
    if recovered:
        row["raw_payload"]["racr"] = 0.0
    return row


@pytest.mark.parametrize("value", [None, -0.0, 0.0, 1.5, 0])
def test_exact_hash_remains_valid(value):
    row = raw() if value is None else signed_row(value)
    assert verify_player_stats_raw(row) is False


def test_recovered_positive_float_zero_reproduces_original_without_mutation():
    original = signed_row()
    recovered = signed_row(recovered=True)
    before = copy.deepcopy(recovered)
    assert recovered["source_record_hash"] == original["source_record_hash"]
    assert verify_player_stats_raw(recovered) is True
    assert recovered == before
    assert copysign(1.0, recovered["raw_payload"]["racr"]) == 1.0
    assert copysign(1.0, original["raw_payload"]["racr"]) == -1.0


@pytest.mark.parametrize("value", [0, False, "0.0", None, 1.0, -0.0])
def test_only_recovered_positive_float_zero_qualifies(value):
    row = signed_row(recovered=True)
    row["raw_payload"]["racr"] = value
    if type(value) is float and copysign(1.0, value) < 0:
        # An exact negative-zero hash is valid; mismatched hashes still fail.
        row["source_record_hash"] = "f" * 64
    with pytest.raises(ValueError, match="integrity mismatch"):
        verify_player_stats_raw(row)


@pytest.mark.parametrize(
    "change",
    [
        "hash",
        "missing_racr",
        "receiving_yards",
        "rushing_yards",
        "player_id",
        "game_id",
        "projection",
    ],
)
def test_other_corruption_remains_blocking(change):
    row = signed_row(recovered=True)
    if change == "hash":
        row["source_record_hash"] = "f" * 64
    elif change == "missing_racr":
        del row["raw_payload"]["racr"]
    elif change == "projection":
        row["receiving_yards"] += 1
    else:
        row["raw_payload"][change] = (
            B if change == "player_id" else "2024_02_A_B" if change == "game_id" else 5
        )
    with pytest.raises(ValueError, match="integrity mismatch"):
        verify_player_stats_raw(row)


def test_compatibility_preflight_count_and_fingerprints_are_deterministic():
    row = signed_row(recovered=True)
    engine = Engine(data([row]))
    saved = copy.deepcopy(engine.inputs)
    first, second = plan_for(engine), plan_for(engine)
    assert first["counts"]["signed_zero_compatibility_rows"] == 1
    assert first["plan_fingerprint"] == second["plan_fingerprint"]
    assert first["snapshot_fingerprint"] == second["snapshot_fingerprint"]
    assert first["snapshot"]["rows"][0]["source_record_hash"] == row["source_record_hash"]
    assert first["candidates"][0]["gsis_id"] == A
    assert engine.inputs == saved and not engine.audits
