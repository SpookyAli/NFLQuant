"""Closed comparative diagnostic contracts; no operational authorization."""

import json
import math
from pathlib import Path
from statistics import median

CONTRACT = "remediation_memory_comparison_v1_2"
MANIFEST = "remediation_memory_comparison_manifest_v1_2"
BASE = "5237d85045a4138764ed06fc67b3eaa6aa67ca26"
MEASURED = "575ce5ed7d464fc4632a3301f65b325ecbe9e644"
SOURCE = "src/nfl_quant/core/players/synchronization/source.py"
ORIGINAL_SHA = "b143b823d8d9455c83c2e984ec6e8d21fa66db330c92ac578feaf9ff44fce9d9"
CANDIDATE_SHA = "d72ce0def02c61e04163af96afbf7d6ebf6ce3ff39bcf9d7b5d375b139283c28"
ORIGINAL_BLOB = "c730ad1484fb2525ec8779137264c3af25cdf4f9"
PATCH_SHA = "1feba67c088d08e9223ae12f78508d276c5abc533de9464bf1f6b499e3ba3eb2"
HISTORICAL_SHA = "545dc63bc46a242473d10c84f30a15ff7153d5ea6827211e31e4a41e283ce83a"
ACCEPTANCE_SHA = "00f308a66b218ced6b616e233a2baaf487465ad87d45998be3a7e532978c3841"
ACCEPTANCE_RECEIPT_SHA = "ce2de5104e69fb1ded2385ca2a8470588eb5d4e04c34f1662e0fbf8b906c87ca"
ORDER = ["original", "candidate", "candidate", "original", "original", "candidate"]
LIVE_LIMITS = dict(
    wall_seconds=900, process_mib=12288, available_mib=8192, sample_ms=100, startup_seconds=30
)
SYNTHETIC_LIMITS = dict(LIVE_LIMITS)

OPTIONS = dict(stream_results=True, max_row_buffer=2000)
PROTOCOL = dict(
    order=ORDER,
    pairs=3,
    memory_ratio=0.70,
    every_memory_ratio=1.0,
    runtime_median=1.10,
    runtime_pair=1.15,
    original_variability=0.10,
    pbp_median_divergence=0.10,
    pbp_pair_divergence=0.15,
    historical_native_mib=5767.61171875,
    historical_private_mib=6123.43046875,
    pbp_convention="abs(C-O)/((C+O)/2)",
)


class ContractError(ValueError):
    """Fixed safe reason codes; no SQL/configuration secrets."""


def require(condition, code):
    if not condition:
        raise ContractError(code)


def exact(value, keys, code="INVALID_FIELDS"):
    require(isinstance(value, dict) and set(value) == set(keys), code)


def number(value, *, positive=True):
    require(
        type(value) in (int, float)
        and math.isfinite(value)
        and (value > 0 if positive else value >= 0),
        "INVALID_MEASUREMENT",
    )
    return value


def ordinal(arm, index):
    require(
        type(index) is int and 1 <= index <= 6 and arm == ORDER[index - 1], "ARM_ORDINAL_MISMATCH"
    )


def evaluate(rows):
    """Pure preregistered arithmetic after independent receipt/gate validation."""
    require(isinstance(rows, list) and len(rows) == 6, "INCOMPLETE_PROTOCOL")
    for i, row in enumerate(rows, 1):
        exact(row, ("arm", "ordinal", "native_peak", "private_peak", "discovery", "load", "pbp"))
        ordinal(row["arm"], row["ordinal"])
        require(row["ordinal"] == i, "REORDERED_PROTOCOL")
        for key in ("native_peak", "private_peak", "discovery", "load", "pbp"):
            number(row[key])
    originals, candidates = [], []
    for a, b in zip(rows[::2], rows[1::2], strict=True):
        originals.append(a if a["arm"] == "original" else b)
        candidates.append(a if a["arm"] == "candidate" else b)
    ratios = {
        key: [c[key] / o[key] for o, c in zip(originals, candidates, strict=True)]
        for key in ("native_peak", "private_peak", "discovery", "load")
    }
    memory = all(
        max(ratios[k]) < 1
        and median(ratios[k]) <= 0.70
        and median(c[k] for c in candidates) <= 0.70 * median(o[k] for o in originals)
        for k in ("native_peak", "private_peak")
    )
    runtime = all(
        median(ratios[k]) <= 1.10 and max(ratios[k]) <= 1.15 for k in ("discovery", "load")
    )
    original_times = [o["discovery"] for o in originals]
    variable = (max(original_times) - min(original_times)) / median(original_times) > 0.10

    def divergence(a, b):
        return abs(a - b) / ((a + b) / 2)

    pbp_pairs = [divergence(o["pbp"], c["pbp"]) for o, c in zip(originals, candidates, strict=True)]
    pbp_medians = divergence(
        median(o["pbp"] for o in originals), median(c["pbp"] for c in candidates)
    )
    historical = (
        median(c["native_peak"] for c in candidates) / 2**20 <= PROTOCOL["historical_native_mib"]
        and median(c["private_peak"] for c in candidates) / 2**20
        <= PROTOCOL["historical_private_mib"]
    )
    reasons = []
    if variable:
        reasons.append("ORIGINAL_RUNTIME_VARIABILITY")
    if max(pbp_pairs) > 0.15 or pbp_medians > 0.10:
        reasons.append("PBP_DIVERGENCE")
    if memory != historical:
        reasons.append("HISTORICAL_PAIRED_DISAGREEMENT")
    status = (
        "INCONCLUSIVE_RUNTIME"
        if reasons
        else "RUNTIME_REGRESSION"
        if not runtime
        else "INSUFFICIENT_MEMORY"
        if not memory
        else "ACCEPTED"
    )
    return dict(
        status=status,
        reasons=reasons,
        paired_ratios=ratios,
        pbp_pair_divergence=pbp_pairs,
        pbp_median_divergence=pbp_medians,
        historical_targets_met=historical,
        memory_criteria_met=memory,
        runtime_criteria_met=runtime,
        automatic_progression=False,
        operational_apply_authorized=False,
    )


def load_json(path):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "AMBIGUOUS_JSON")
            result[key] = value
        return result

    def invalid(value):
        raise ContractError("NONFINITE_JSON")

    return json.loads(
        Path(path).read_text("utf-8-sig"), object_pairs_hook=pairs, parse_constant=invalid
    )
