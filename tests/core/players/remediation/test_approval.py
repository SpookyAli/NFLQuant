"""Explicit plan-bound synthetic review acceptance and complete-batch semantics."""

from copy import deepcopy

import pytest

from nfl_quant.core.players.remediation.approval import seal_approval
from nfl_quant.core.players.remediation.approval_contract import (
    ApprovalValidationError,
    approval_fingerprint,
)
from nfl_quant.core.players.remediation.approval_validation import (
    validate_approval,
    validate_validation_report,
)
from nfl_quant.core.players.remediation.contracts import digest

from .approval_fixtures import ATTACH_ACKS, ROUTING_ACKS, SPLIT_ACKS, authored_review, plan_for


@pytest.mark.parametrize(
    "scenario,eligible",
    [
        ("attachment", True),
        ("split", True),
        ("independent", True),
        ("two_splits", True),
        ("attach_split", True),
        ("mixed_noop", True),
        ("mixed_routing", True),
        ("resolved", False),
        ("routing", False),
        ("mixed", False),
        ("invalid_block", False),
    ],
)
def test_integrated_explicit_review_acceptance(tmp_path, scenario, eligible):
    plan = plan_for(tmp_path, scenario)
    draft = authored_review(plan)
    original_plan, original_draft = deepcopy(plan), deepcopy(draft)
    approval = seal_approval(plan, draft)
    report = validate_approval(plan, approval)
    assert validate_validation_report(plan, approval, report) == report
    assert plan == original_plan and draft == original_draft
    assert report["complete_batch_review_eligible"] is eligible
    assert report["review_coverage_status"] == "COMPLETE" and report["review_complete"]
    assert report["candidate_count"] == len(plan["candidates"])
    assert report["plan_proposed_mutation_counts"] == plan["expected_mutation_counts"]
    assert report["scope_unresolved_source_rows"] == plan["counts"]["scope_unresolved_source_rows"]
    assert not any(report["safety"].values())
    assert all(
        d["candidate_fingerprint"]
        == digest(
            next(c for c in plan["candidates"] if c["pending_gsis_id"] == d["pending_gsis_id"])
        )
        for d in approval["decisions"]
    )
    if scenario == "invalid_block":
        assert approval["decisions"][0]["pending_gsis_id"] == "invalid-gsis"
    # Isolated returned data must not mutate the authored review or plan.
    report["plan_proposed_mutation_counts"]["gsis_links_inserted"] = 999
    approval["decisions"][0]["review_basis"] = "changed returned data"
    assert plan == original_plan and draft == original_draft


@pytest.mark.parametrize("choice", ["reject", "defer"])
@pytest.mark.parametrize(
    "scenario", ["attachment", "split", "resolved", "routing", "invalid_block"]
)
def test_explicit_rejection_and_deferral_are_valid_noneligible_data(tmp_path, choice, scenario):
    plan = plan_for(tmp_path, scenario)
    choices = {c["pending_gsis_id"]: choice for c in plan["candidates"]}
    approval = seal_approval(plan, authored_review(plan, choices))
    report = validate_approval(plan, approval)
    assert not report["complete_batch_review_eligible"]
    assert report["decision_counts"][choice] == len(plan["candidates"])
    assert report["review_complete"] is (choice == "reject")
    assert all(d["risk_acknowledgements"] == {} for d in approval["decisions"])


def test_mixed_approved_deferred_batch_never_exposes_an_authorized_subset(tmp_path):
    plan = plan_for(tmp_path, "two_splits")
    second = plan["candidates"][1]["pending_gsis_id"]
    report = validate_approval(plan, seal_approval(plan, authored_review(plan, {second: "defer"})))
    assert report["decision_counts"]["approve"] == report["decision_counts"]["defer"] == 1
    assert not report["complete_batch_review_eligible"]
    assert report["plan_proposed_mutation_counts"]["espn_ownership_transfers"] == 2
    assert not report["safety"]["approved_subset_generated"]
    assert "approved_candidates" not in report and "proposed_operations" not in report


def test_separately_planned_subset_retains_scope_wide_unresolved_counts(tmp_path):
    plan = plan_for(tmp_path, "independent", subset=True)
    report = validate_approval(plan, seal_approval(plan, authored_review(plan)))
    assert report["candidate_count"] == 1 and report["complete_batch_review_eligible"]
    assert report["scope_unresolved_source_rows"] == 2


@pytest.mark.parametrize(
    "scenario,risks",
    [("attachment", ATTACH_ACKS), ("split", SPLIT_ACKS), ("routing", ROUTING_ACKS)],
)
def test_action_specific_acknowledgements_bind_the_exact_contract(tmp_path, scenario, risks):
    plan = plan_for(tmp_path, scenario)
    approval = seal_approval(plan, authored_review(plan))
    assert approval["decisions"][0]["risk_acknowledgements"] == risks
    assert approval["approval_fingerprint"] == approval_fingerprint(approval)


def test_decision_order_and_object_key_order_normalization_are_deterministic(tmp_path):
    plan = plan_for(tmp_path, "two_splits")
    draft = authored_review(plan)
    first = seal_approval(plan, draft)
    draft["decisions"].reverse()
    second = seal_approval(dict(reversed(list(plan.items()))), dict(reversed(list(draft.items()))))
    assert first == second
    assert [d["pending_gsis_id"] for d in first["decisions"]] == sorted(plan["candidate_filter"])
    assert validate_approval(plan, first) == validate_approval(plan, second)
    second["decisions"].reverse()
    with pytest.raises(ApprovalValidationError, match="APPROVAL_DECISION_ORDER"):
        validate_approval(plan, second)


@pytest.mark.parametrize("changed", ["reviewed_at", "review_reference", "review_basis", "decision"])
def test_semantic_review_changes_alter_approval_fingerprint(tmp_path, changed):
    plan = plan_for(tmp_path)
    draft = authored_review(plan)
    first = seal_approval(plan, draft)
    if changed == "reviewed_at":
        draft[changed] = "2026-12-03T12:01:00+00:00"
    elif changed == "review_reference":
        draft[changed] = "SYNTHETIC_DIFFERENT_REVIEW"
    elif changed == "review_basis":
        draft["decisions"][0][changed] = "Different synthetic review basis"
    else:
        draft["decisions"][0]["decision"] = "reject"
        draft["decisions"][0]["risk_acknowledgements"] = {}
    second = seal_approval(plan, draft)
    assert first["approval_fingerprint"] != second["approval_fingerprint"]


def test_incidental_plan_clock_is_not_a_review_timestamp_or_fingerprint_change(tmp_path):
    plan = plan_for(tmp_path)
    draft = authored_review(plan)
    first = seal_approval(plan, draft)
    plan["created_at"] = "2026-12-03T14:00:00+00:00"
    assert seal_approval(plan, draft) == first
    assert first["reviewed_at"] == draft["reviewed_at"]


@pytest.mark.parametrize("field", ["complete_batch_review_eligible", "safety", "candidate_count"])
def test_rehashed_validation_report_cannot_claim_different_semantics(tmp_path, field):
    from nfl_quant.core.players.remediation.approval_contract import validation_fingerprint

    plan = plan_for(tmp_path, "invalid_block")
    approval = seal_approval(plan, authored_review(plan))
    report = validate_approval(plan, approval)
    if field == "safety":
        report[field]["operationally_authorized"] = True
    elif field == "candidate_count":
        report[field] = True
    else:
        report[field] = True
    report["validation_fingerprint"] = validation_fingerprint(report)
    with pytest.raises(ApprovalValidationError, match="APPROVAL_REPORT_INVALID"):
        validate_validation_report(plan, approval, report)
