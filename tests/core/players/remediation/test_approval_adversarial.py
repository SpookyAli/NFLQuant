"""Correct hashes and explicit text cannot bypass exact plan/risk/review semantics."""

from copy import deepcopy

import pytest

from nfl_quant.core.players.remediation.approval import seal_approval
from nfl_quant.core.players.remediation.approval_contract import (
    DECISION_FIELDS,
    ROOT_FIELDS,
    ApprovalValidationError,
    approval_fingerprint,
)
from nfl_quant.core.players.remediation.approval_validation import validate_approval
from nfl_quant.core.players.remediation.plan_contract import semantic_fingerprint

from .approval_fixtures import (
    ATTACH_ACKS,
    ROOT_ACKS,
    ROUTING_ACKS,
    SPLIT_ACKS,
    authored_review,
    plan_for,
)
from .test_discovery_validation import assign


@pytest.mark.parametrize(
    "path,value",
    [
        (("contract_version",), "other"),
        (("plan_contract_version",), "other"),
        (("resolver_version",), "other"),
        (("planner_version",), "other"),
        (("discovery_contract_version",), "other"),
        (("plan_fingerprint",), "f" * 64),
        (("discovery_fingerprint",), "f" * 64),
        (("source_snapshot_fingerprint",), "f" * 64),
        (("external_evidence_fingerprint",), "f" * 64),
        (("identity_state_fingerprint",), "f" * 64),
        (("dependency_fingerprint",), "f" * 64),
        (("batch_preservation_fingerprint",), "f" * 64),
        (("source_id",), 99),
        (("source_id",), True),
        (("source_id",), 1.0),
        (("source_id",), "1"),
        (("selections", 0, "season"), 2025),
        (("selections", 0, "ingestion_run_id"), 99),
        (("candidate_filter",), []),
        (("candidate_filter",), ["*"]),
        (("expected_mutation_counts", "espn_ownership_transfers"), True),
        (("expected_mutation_counts", "raw_records_modified"), 1),
        (("review_reference",), " "),
        (("review_reference",), 1),
        (("reviewed_at",), "2026-12-03T12:00:00"),
        (("reviewed_at",), None),
        (("reviewed_at",), "invalid"),
        (("decisions", 0, "action"), "NO_OP"),
        (("decisions", 0, "decision"), "approve_all"),
        (("decisions", 0, "decision"), True),
        (("decisions", 0, "candidate_fingerprint"), "f" * 64),
        (("decisions", 0, "affected_rows"), True),
        (("decisions", 0, "expected_before", "aliases", 0, "player_external_id"), 999),
        (("decisions", 0, "expected_before", "aliases", 0, "player_id"), 999),
        (
            ("decisions", 0, "expected_before", "aliases", 0, "created_at"),
            "2020-01-01T00:00:00+00:00",
        ),
        (("decisions", 0, "expected_before", "players", 0, "player_id"), 999),
        (("decisions", 0, "expected_after_fingerprint"), "f" * 64),
        (("decisions", 0, "candidate_preservation_fingerprint"), "f" * 64),
        (("decisions", 0, "dependency_refs", "relational_refs"), []),
        (("decisions", 0, "dependency_refs", "coverage_reference"), "unknown"),
        (("decisions", 0, "evidence_refs", "external_evidence_refs"), []),
        (("decisions", 0, "evidence_refs", "external_identity_record_refs"), []),
        (("decisions", 0, "proposed_operations", 2, "expected_alias", "player_id"), 999),
        (("decisions", 0, "proposed_operations", 1, "external_id"), "legacy"),
        (
            ("decisions", 0, "proposed_operations", 0, "destination"),
            {"kind": "existing_player", "player_id": 999},
        ),
        (("decisions", 0, "expected_mutation_counts", "canonical_players_created"), 0),
        (("decisions", 0, "review_basis"), ""),
        (("decisions", 0, "review_reference"), ""),
    ],
)
def test_rehashed_inconsistent_approval_is_rejected(tmp_path, path, value):
    plan = plan_for(tmp_path, "split")
    approval = seal_approval(plan, authored_review(plan))
    assign(approval, path, value)
    approval["approval_fingerprint"] = approval_fingerprint(approval)
    with pytest.raises(ApprovalValidationError):
        validate_approval(plan, approval)


@pytest.mark.parametrize("field", [f for f in ROOT_FIELDS.split() if f != "approval_fingerprint"])
def test_sealing_never_fills_a_missing_root_field(tmp_path, field):
    plan = plan_for(tmp_path)
    draft = authored_review(plan)
    del draft[field]
    with pytest.raises(ApprovalValidationError):
        seal_approval(plan, draft)


@pytest.mark.parametrize("field", DECISION_FIELDS.split())
def test_sealing_never_fills_a_missing_candidate_field(tmp_path, field):
    plan = plan_for(tmp_path)
    draft = authored_review(plan)
    del draft["decisions"][0][field]
    with pytest.raises(ApprovalValidationError):
        seal_approval(plan, draft)


RISK_CASES = [("attachment", True, k) for k in ROOT_ACKS] + [
    (scenario, False, key)
    for scenario, risks in (
        ("attachment", ATTACH_ACKS),
        ("split", SPLIT_ACKS),
        ("routing", ROUTING_ACKS),
    )
    for key in risks
]


@pytest.mark.parametrize("scenario,root,key", RISK_CASES)
@pytest.mark.parametrize("value", [False, 1, 1.0, "true", None, "missing"])
def test_every_required_acknowledgement_is_an_explicit_boolean_true(
    tmp_path, scenario, root, key, value
):
    plan = plan_for(tmp_path, scenario)
    draft = authored_review(plan)
    risks = (
        draft["risk_acknowledgements"] if root else draft["decisions"][0]["risk_acknowledgements"]
    )
    if value == "missing":
        del risks[key]
    else:
        risks[key] = value
    with pytest.raises(ApprovalValidationError):
        seal_approval(plan, draft)


@pytest.mark.parametrize(
    "scenario,choice",
    [
        ("resolved", "approve"),
        ("routing", "approve"),
        ("invalid_block", "approve"),
        ("attachment", "acknowledge"),
        ("split", "acknowledge"),
    ],
)
def test_action_decision_incompatibility_cannot_override_a_plan(tmp_path, scenario, choice):
    plan = plan_for(tmp_path, scenario)
    draft = authored_review(plan, {c["pending_gsis_id"]: choice for c in plan["candidates"]})
    with pytest.raises(ApprovalValidationError, match="APPROVAL_DECISION_INCOMPATIBLE"):
        seal_approval(plan, draft)


@pytest.mark.parametrize(
    "change", ["missing", "duplicate", "unknown", "wildcard", "subset", "reverse_filter"]
)
def test_exact_candidate_population_is_required(tmp_path, change):
    plan = plan_for(tmp_path, "independent")
    draft = authored_review(plan)
    if change == "missing":
        draft["decisions"].pop()
    elif change == "duplicate":
        draft["decisions"].append(deepcopy(draft["decisions"][0]))
    elif change in {"unknown", "wildcard"}:
        draft["decisions"][0]["pending_gsis_id"] = "*" if change == "wildcard" else "00-9999999"
    elif change == "reverse_filter":
        draft["candidate_filter"].reverse()
    else:
        draft["candidate_filter"].pop()
        draft["decisions"].pop()
    with pytest.raises(ApprovalValidationError):
        seal_approval(plan, draft)


@pytest.mark.parametrize(
    "scenario", ["attachment", "split", "resolved", "routing", "invalid_block"]
)
@pytest.mark.parametrize("choice", ["reject", "defer"])
def test_rejection_or_deferral_cannot_carry_action_approval_acknowledgements(
    tmp_path, scenario, choice
):
    plan = plan_for(tmp_path, scenario)
    draft = authored_review(plan, {c["pending_gsis_id"]: choice for c in plan["candidates"]})
    draft["decisions"][0]["risk_acknowledgements"] = dict(ATTACH_ACKS)
    with pytest.raises(ApprovalValidationError):
        seal_approval(plan, draft)


@pytest.mark.parametrize("area", ["root", "decision", "root_risk", "decision_risk"])
def test_extra_fields_and_override_acknowledgements_are_rejected(tmp_path, area):
    plan = plan_for(tmp_path)
    draft = authored_review(plan)
    target = {
        "root": draft,
        "decision": draft["decisions"][0],
        "root_risk": draft["risk_acknowledgements"],
        "decision_risk": draft["decisions"][0]["risk_acknowledgements"],
    }[area]
    target["force_override"] = True
    with pytest.raises(ApprovalValidationError):
        seal_approval(plan, draft)


@pytest.mark.parametrize("change", ["added", "removed", "reordered", "fabricated_id"])
def test_exact_operation_review_cannot_be_repaired_during_sealing(tmp_path, change):
    plan = plan_for(tmp_path, "split")
    draft = authored_review(plan)
    operations = draft["decisions"][0]["proposed_operations"]
    if change == "added":
        operations.append(dict(operation="DELETE_PLAYER"))
    elif change == "removed":
        operations.pop()
    elif change == "reordered":
        operations.reverse()
    else:
        operations[0]["destination"]["player_id"] = 9001
    with pytest.raises(ApprovalValidationError):
        seal_approval(plan, draft)


@pytest.mark.parametrize(
    "change",
    ["fingerprint", "operations", "preservation", "obsolete", "validated_flag", "eligibility"],
)
def test_plan_must_pass_accepted_semantic_validation_before_review_evaluation(tmp_path, change):
    plan = plan_for(tmp_path, "split")
    if change == "fingerprint":
        plan["plan_fingerprint"] = "f" * 64
    else:
        if change == "operations":
            plan["candidates"][0]["proposed_operations"].reverse()
        elif change == "preservation":
            plan["batch_preservation"]["existing_player_rows"] = []
        elif change == "obsolete":
            del plan["batch_preservation"]
        elif change == "validated_flag":
            plan["validated"] = True
        else:
            plan["batch_status"]["complete_mutation_batch_eligible"] = False
        plan["plan_fingerprint"] = semantic_fingerprint(plan, "plan_fingerprint")
    with pytest.raises(ApprovalValidationError, match="APPROVAL_PLAN_INVALID"):
        seal_approval(plan, {})


def test_sealed_manifest_requires_its_fingerprint_and_sealing_never_replaces_it(tmp_path):
    plan = plan_for(tmp_path)
    draft = authored_review(plan)
    with pytest.raises(ApprovalValidationError):
        validate_approval(plan, draft)
    approval = seal_approval(plan, draft)
    with pytest.raises(ApprovalValidationError):
        seal_approval(plan, approval)
    approval["approval_fingerprint"] = "f" * 64
    with pytest.raises(ApprovalValidationError, match="APPROVAL_FINGERPRINT_MISMATCH"):
        validate_approval(plan, approval)
