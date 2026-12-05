"""Preregistered arithmetic, invalid inputs and exact unrounded thresholds."""

import copy

import pytest

from nfl_quant.diagnostics.remediation_memory_comparison.contracts import (
    ORDER,
    ContractError,
    evaluate,
)


def rows():
    return [
        dict(
            arm=arm,
            ordinal=i,
            native_peak=8_000_000_000 if arm == "original" else 5_600_000_000,
            private_peak=8_000_000_000 if arm == "original" else 5_600_000_000,
            discovery=100,
            load=20,
            pbp=50,
        )
        for i, arm in enumerate(ORDER, 1)
    ]


def test_exact_memory_threshold_and_no_automatic_authority():
    result = evaluate(rows())
    assert result["status"] == "ACCEPTED"
    assert not result["automatic_progression"] and not result["operational_apply_authorized"]


@pytest.mark.parametrize("field", ["native_peak", "private_peak", "discovery", "load", "pbp"])
@pytest.mark.parametrize("value", [0, -1, float("nan"), float("inf"), True, "100", None])
def test_invalid_measurements_rejected(field, value):
    data = rows()
    data[0][field] = value
    with pytest.raises(ContractError, match="INVALID_MEASUREMENT"):
        evaluate(data)


@pytest.mark.parametrize(
    "mutation", ["short", "duplicate", "reorder", "wrong_arm", "bool_ordinal", "extra_field"]
)
def test_exact_protocol_not_favorable_subset(mutation):
    data = rows()
    if mutation == "short":
        data.pop()
    elif mutation == "duplicate":
        data[-1] = copy.deepcopy(data[0])
    elif mutation == "reorder":
        data[0], data[1] = data[1], data[0]
    elif mutation == "wrong_arm":
        data[0]["arm"] = "candidate"
    elif mutation == "bool_ordinal":
        data[0]["ordinal"] = True
    else:
        data[0]["hidden_override"] = True
    with pytest.raises(ContractError):
        evaluate(data)


@pytest.mark.parametrize("field", ["discovery", "load"])
def test_runtime_exact_median_and_pair_boundaries(field):
    data = rows()
    for row in data:
        if row["arm"] == "candidate":
            row[field] *= 1.10
    assert evaluate(data)["status"] == "ACCEPTED"
    candidates = [r for r in data if r["arm"] == "candidate"]
    original = 100 if field == "discovery" else 20
    candidates[0][field] = original * 1.15
    assert evaluate(data)["status"] == "ACCEPTED"
    candidates[0][field] += 0.00001
    assert evaluate(data)["status"] == "RUNTIME_REGRESSION"


def test_original_runtime_variability_threshold():
    data = rows()
    original = [r for r in data if r["arm"] == "original"]
    original[-1]["discovery"] = 110
    assert evaluate(data)["status"] == "ACCEPTED"
    original[-1]["discovery"] += 0.00001
    assert evaluate(data)["status"] == "INCONCLUSIVE_RUNTIME"


def test_symmetric_pbp_median_boundary():
    data = rows()
    for row in data:
        row["pbp"] = 19 if row["arm"] == "original" else 21
    assert evaluate(data)["status"] == "ACCEPTED"
    for row in data:
        if row["arm"] == "candidate":
            row["pbp"] += 0.00001
    assert evaluate(data)["status"] == "INCONCLUSIVE_RUNTIME"


def test_symmetric_pbp_individual_boundary():
    data = rows()
    for row in data:
        row["pbp"] = 37
    data[1]["pbp"] = 43
    assert evaluate(data)["status"] == "ACCEPTED"
    data[1]["pbp"] += 0.00001
    assert evaluate(data)["status"] == "INCONCLUSIVE_RUNTIME"


def test_insufficient_memory_and_historical_disagreement_distinct():
    data = rows()
    for row in data:
        if row["arm"] == "candidate":
            row["native_peak"] = row["private_peak"] = 8_000_000_000
    assert evaluate(data)["status"] == "INSUFFICIENT_MEMORY"
    for row in data:
        if row["arm"] == "candidate":
            row["native_peak"] = 5_600_000_001
            row["private_peak"] = 5_600_000_001
    result = evaluate(data)
    assert (
        result["status"] == "INCONCLUSIVE_RUNTIME"
        and "HISTORICAL_PAIRED_DISAGREEMENT" in result["reasons"]
    )
