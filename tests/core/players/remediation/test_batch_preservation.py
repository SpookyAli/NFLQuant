"""CRD-F014: one operation-derived global partition, separate local preservation."""

from copy import deepcopy

import pytest

from nfl_quant.core.players.remediation.plan_contract import (
    PlanValidationError,
    semantic_fingerprint,
)
from nfl_quant.core.players.remediation.plan_validation import validate_plan
from nfl_quant.core.players.remediation.planner import build_plan

from .planner_fixtures import integrated_report, rehash


@pytest.mark.parametrize(
    "scenario,transfers",
    [
        ("two_splits", 2),
        ("attach_split", 1),
        ("independent", 0),
        ("mixed_split", 1),
        ("resolved", 0),
        ("routing", 0),
    ],
)
def test_final_operations_partition_every_recorded_alias_once(tmp_path, scenario, transfers):
    report = integrated_report(tmp_path, scenario)
    plan = build_plan(report)
    validate_plan(plan, report)
    preservation = plan["batch_preservation"]
    assert preservation["existing_player_rows"] == report["evidence_inventory"]["players"]
    unchanged = {a["player_external_id"] for a in preservation["unchanged_alias_rows"]}
    transferred = {
        r["expected_alias"]["player_external_id"] for r in preservation["transferred_alias_rows"]
    }
    assert len(transferred) == transfers
    assert not unchanged & transferred
    assert unchanged | transferred == {
        a["player_external_id"] for a in report["evidence_inventory"]["aliases"]
    }
    assert transferred == {
        op["expected_alias"]["player_external_id"]
        for c in plan["candidates"]
        for op in c["proposed_operations"]
        if op["operation"] == "TRANSFER_ESPN_ALIAS"
    }
    for candidate in plan["candidates"]:
        local = candidate["preservation_requirements"]
        assert "unaffected_alias_refs" not in local
        assert local["batch_preservation_reference"] == "batch_preservation"
        if candidate["action"] == "SPLIT_MISLINKED_IDENTITY":
            operation = candidate["proposed_operations"][2]
            assert local["transferred_alias_expected_owner"] == {
                "kind": "existing_player",
                "player_id": operation["expected_alias"]["player_id"],
            }
        else:
            assert local["transferred_alias_expected_owner"] is None
        assert not candidate["operationally_authorized"]


def test_conflicting_splits_contribute_no_transfers_to_batch_inventory(tmp_path):
    report = integrated_report(tmp_path, "shared_splits")
    for candidate in report["candidates"]:
        candidate.update(
            disposition="POTENTIAL_SPLIT_MISLINKED_IDENTITY",
            state="verified_split_candidate",
            blocking_reason_codes=[],
            evidence_status="SUPPORTED",
            dependency_status="CHECKED",
        )
    report["counts"]["blocked_candidates"] = 0
    rehash(report)
    plan = build_plan(report)
    assert all(c["action"] == "BLOCK" and not c["proposed_operations"] for c in plan["candidates"])
    assert plan["batch_preservation"]["transferred_alias_rows"] == []
    assert (
        plan["batch_preservation"]["unchanged_alias_rows"]
        == report["evidence_inventory"]["aliases"]
    )
    validate_plan(plan, report)


@pytest.mark.parametrize(
    "change",
    [
        "missing_alias",
        "missing_transfer",
        "overlap",
        "unknown_alias",
        "wrong_owner",
        "wrong_destination",
        "historical_transfer",
        "missing_player",
        "duplicate_alias",
        "candidate_owner",
        "candidate_reference",
        "unexpected",
    ],
)
def test_correctly_rehashed_preservation_tampering_is_rejected(tmp_path, change):
    plan = build_plan(integrated_report(tmp_path, "two_splits"))
    preservation = plan["batch_preservation"]
    if change == "missing_alias":
        preservation["unchanged_alias_rows"].pop()
    elif change == "missing_transfer":
        preservation["transferred_alias_rows"].pop()
    elif change == "overlap":
        preservation["unchanged_alias_rows"].append(
            deepcopy(preservation["transferred_alias_rows"][0]["expected_alias"])
        )
    elif change == "unknown_alias":
        preservation["unchanged_alias_rows"][0]["player_external_id"] = 999
    elif change == "wrong_owner":
        preservation["transferred_alias_rows"][0]["expected_alias"]["player_id"] = 999
    elif change == "wrong_destination":
        preservation["transferred_alias_rows"][0]["destination"]["logical_ref"] = "unknown"
    elif change == "historical_transfer":
        row = preservation["unchanged_alias_rows"].pop()
        preservation["transferred_alias_rows"].append(
            dict(
                expected_alias=row,
                destination=deepcopy(preservation["transferred_alias_rows"][0]["destination"]),
            )
        )
    elif change == "missing_player":
        preservation["existing_player_rows"].pop()
    elif change == "duplicate_alias":
        preservation["unchanged_alias_rows"].append(
            deepcopy(preservation["unchanged_alias_rows"][0])
        )
    elif change == "candidate_owner":
        plan["candidates"][0]["preservation_requirements"]["transferred_alias_expected_owner"][
            "player_id"
        ] = 999
    elif change == "candidate_reference":
        plan["candidates"][0]["preservation_requirements"]["batch_preservation_reference"] = (
            "missing"
        )
    else:
        preservation["unverified_total"] = 0
    plan["plan_fingerprint"] = semantic_fingerprint(plan, "plan_fingerprint")
    with pytest.raises(PlanValidationError):
        validate_plan(plan)


def test_preservation_partition_is_independent_of_candidate_processing_order(tmp_path):
    report = integrated_report(tmp_path, "two_splits")
    first = build_plan(report)
    original_hash = report["discovery_fingerprint"]
    report["candidates"].reverse()
    rehash(report)
    second = build_plan(report)
    assert first["batch_preservation"] == second["batch_preservation"]
    assert first["candidates"] == second["candidates"]
    # Discovery binds its array order; its inherited fingerprint is not rewritten
    # to manufacture plan fingerprint equality for a differently hashed input.
    assert report["discovery_fingerprint"] != original_hash
    validate_plan(second, report)
