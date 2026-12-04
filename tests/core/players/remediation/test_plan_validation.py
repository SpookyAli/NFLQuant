"""Correct hashes do not authorize invalid symbolic ownership or mutation semantics."""

import pytest

from nfl_quant.core.players.remediation.plan_contract import (
    PlanValidationError,
    semantic_fingerprint,
)
from nfl_quant.core.players.remediation.plan_validation import validate_plan
from nfl_quant.core.players.remediation.planner import build_plan, conflict_inventory

from .planner_fixtures import integrated_report
from .test_discovery_validation import assign


@pytest.mark.parametrize(
    "path,value",
    [
        (("contract_version",), "other"),
        (("planner_version",), "other"),
        (("source_id",), True),
        (("candidate_filter",), []),
        (("safety", "operationally_authorized"), True),
        (("safety", "approval_generated"), True),
        (("candidates", 0, "operationally_authorized"), True),
        (("candidates", 0, "requires_operator_review"), False),
        (("candidates", 0, "action"), "ATTACH_VERIFIED_GSIS"),
        (("candidates", 0, "discovery_disposition"), "NO_OP"),
        (
            ("candidates", 0, "expected_before", "pending_owner"),
            {"kind": "existing_player", "player_id": 7},
        ),
        (("candidates", 0, "expected_before", "aliases", 0, "player_id"), 999),
        (
            ("candidates", 0, "expected_after", "new_players", 0),
            {"kind": "existing_player", "player_id": 9001},
        ),
        (
            ("candidates", 0, "proposed_operations", 0, "destination"),
            {"kind": "new_player", "logical_ref": "collision"},
        ),
        (("candidates", 0, "proposed_operations", 1, "external_id"), "legacy"),
        (("candidates", 0, "proposed_operations", 2, "expected_alias", "player_external_id"), 999),
        (
            ("candidates", 0, "proposed_operations", 2, "expected_alias", "created_at"),
            "2020-01-01T00:00:00+00:00",
        ),
        (("candidates", 0, "expected_mutation_counts", "gsis_links_inserted"), True),
        (("expected_mutation_counts", "canonical_players_created"), 0),
        (("expected_mutation_counts", "raw_records_modified"), 1),
        (("counts", "source_appearances_affected"), 99),
        (("batch_status", "operationally_authorized"), True),
        (("integrity_verification", "original_evidence_bytes_reverified"), True),
        (("candidates", 0, "planner_blockers"), ["PLANNER_SCOPE_UNVERIFIED"]),
    ],
)
def test_rehashed_semantically_invalid_plan_is_rejected(tmp_path, path, value):
    plan = build_plan(integrated_report(tmp_path, "split"))
    assign(plan, path, value)
    plan["plan_fingerprint"] = semantic_fingerprint(plan, "plan_fingerprint")
    with pytest.raises(PlanValidationError):
        validate_plan(plan)


@pytest.mark.parametrize(
    "change", ["reverse", "delete", "historical", "surrogate", "clock", "preservation", "extra"]
)
def test_operation_and_preservation_tampering_cannot_be_hidden(tmp_path, change):
    plan = build_plan(integrated_report(tmp_path, "split"))
    candidate = plan["candidates"][0]
    if change == "reverse":
        candidate["proposed_operations"].reverse()
    elif change == "delete":
        candidate["proposed_operations"].append({"operation": "DELETE_PLAYER"})
    elif change == "historical":
        historical = next(
            a for a in candidate["expected_after"]["aliases"] if a["external_id"] == "legacy"
        )
        historical["owner"] = candidate["expected_after"]["new_players"][0]
    elif change in {"surrogate", "clock"}:
        added = next(
            a for a in candidate["expected_after"]["aliases"] if "player_external_id" not in a
        )
        added["player_external_id" if change == "surrogate" else "created_at"] = 9001
    elif change == "preservation":
        candidate["preservation_requirements"]["historical_gsis_aliases"] = []
    else:
        candidate["proposed_operations"][0]["sql"] = "not permitted"
    plan["plan_fingerprint"] = semantic_fingerprint(plan, "plan_fingerprint")
    with pytest.raises(PlanValidationError):
        validate_plan(plan)


def test_exact_original_discovery_binding_is_required(tmp_path):
    report = integrated_report(tmp_path)
    plan = build_plan(report)
    report["source_snapshot_fingerprint"] = "f" * 64
    from .planner_fixtures import rehash

    rehash(report)
    with pytest.raises(PlanValidationError):
        validate_plan(plan, report)


@pytest.mark.parametrize("shared", ["owner", "alias", "gsis", "espn"])
def test_all_implicated_conflicts_are_reported_without_choosing_winner(tmp_path, shared):
    report = integrated_report(tmp_path, "independent")
    left, right = report["candidates"]
    if shared == "owner":
        right["canonical_ownership"] = left["canonical_ownership"]
    elif shared == "alias":
        right["relevant_aliases"] = left["relevant_aliases"]
    else:
        right["investigated_identifiers"][shared].extend(left["investigated_identifiers"][shared])
    actions = {c["pending_gsis_id"]: "SPLIT_MISLINKED_IDENTITY" for c in report["candidates"]}
    conflicts = conflict_inventory(report, actions)
    assert len(conflicts) == 1
    assert set(conflicts[0]["candidates"]) == set(report["candidate_filter"])
    report["candidates"].reverse()
    assert conflict_inventory(report, actions) == conflicts


def test_blocked_candidate_cannot_be_promoted_by_rehashing_plan(tmp_path):
    plan = build_plan(integrated_report(tmp_path, "mixed"))
    blocked = next(c for c in plan["candidates"] if c["action"] == "BLOCK")
    blocked["action"] = "ATTACH_VERIFIED_GSIS"
    plan["plan_fingerprint"] = semantic_fingerprint(plan, "plan_fingerprint")
    with pytest.raises(PlanValidationError):
        validate_plan(plan)


def test_symbolic_destination_collision_is_rejected(tmp_path):
    plan = build_plan(integrated_report(tmp_path, "two_splits"))
    left, right = plan["candidates"]
    right["proposed_operations"][0]["destination"] = left["proposed_operations"][0]["destination"]
    plan["plan_fingerprint"] = semantic_fingerprint(plan, "plan_fingerprint")
    with pytest.raises(PlanValidationError):
        validate_plan(plan)
