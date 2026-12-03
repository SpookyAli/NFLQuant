"""Strict manifest structure and semantic value validation."""

import copy

import pytest

from nfl_quant.core.players.remediation.contracts import (
    DiscoveryError,
    strict_json,
    validate_manifest,
)

from .conftest import make_manifest


@pytest.mark.parametrize(
    "mutation",
    [
        "version",
        "extra",
        "artifact_duplicate",
        "claim_duplicate",
        "sha",
        "clock",
        "category",
        "media",
        "review",
        "ids",
        "empty_ref",
        "unknown_artifact",
    ],
)
def test_invalid_manifest(tmp_path, mutation):
    _, value = make_manifest(tmp_path)
    if mutation == "version":
        value["contract_version"] = "unknown"
    elif mutation == "extra":
        value["approval"] = True
    elif mutation == "artifact_duplicate":
        value["artifacts"] *= 2
    elif mutation == "claim_duplicate":
        value["claims"] *= 2
    elif mutation == "sha":
        value["artifacts"][0]["sha256"] = "bad"
    elif mutation == "clock":
        value["artifacts"][0]["retrieved_at_utc"] = "2020-01-01"
    elif mutation == "category":
        value["artifacts"][0]["evidence_category"] = "E7"
    elif mutation == "media":
        value["artifacts"][0]["media_type"] = "pickle"
    elif mutation == "review":
        value["claims"][0]["review_status"] = "approved"
    elif mutation == "ids":
        value["claims"][0]["applicable_identifiers"]["espn"] = [123]
    elif mutation == "empty_ref":
        value["claims"][0]["evidence_refs"] = []
    else:
        value["claims"][0]["evidence_refs"][0]["artifact_id"] = "missing"
    with pytest.raises(DiscoveryError):
        validate_manifest(value)


@pytest.mark.parametrize("payload", ['{"x":1,"x":2}', '{"x":NaN}', '{"x":1e999}', '{"x":Infinity}'])
def test_strict_json(payload):
    with pytest.raises(DiscoveryError):
        strict_json(payload)


def test_normalized_manifest_does_not_mutate_input(tmp_path):
    _, value = make_manifest(tmp_path)
    before = copy.deepcopy(value)
    checked = validate_manifest(value)
    assert checked["artifacts"][0]["retrieved_at_utc"].endswith("+00:00")
    assert value == before
