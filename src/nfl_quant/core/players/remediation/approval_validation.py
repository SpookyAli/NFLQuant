"""Plan-bound offline review validation; no operator authentication or apply service."""

from copy import deepcopy

from .approval_contract import (
    APPROVAL,
    DECISION_FIELDS,
    DECISIONS,
    EVIDENCE_FIELDS,
    ROOT_BINDINGS,
    ROOT_FIELDS,
    ROOT_RISKS,
    ApprovalValidationError,
    allowed_decisions,
    approval_fingerprint,
    ordered_decisions,
    report_identity,
    require,
    risk_fields,
    safety_and_limits,
    same,
    validation_fingerprint,
)
from .contracts import digest
from .plan_contract import MUTATING, PlanValidationError, exact, json_value, sha, stamp, string
from .plan_validation import validate_plan


def check_review(plan, manifest, *, sealed):
    """Validate the accepted full plan before examining any reviewer decisions."""
    try:
        validated = validate_plan(plan)
    except (PlanValidationError, ValueError, TypeError, RecursionError) as exc:
        raise ApprovalValidationError("APPROVAL_PLAN_INVALID") from exc
    try:
        json_value(manifest)
        review = deepcopy(manifest)
        exact(review, ROOT_FIELDS if sealed else ROOT_FIELDS.replace(" approval_fingerprint", ""))
        require(review["contract_version"] == APPROVAL, "APPROVAL_VERSION_MISMATCH")
        for approval_key, plan_key in ROOT_BINDINGS.items():
            same(review[approval_key], validated[plan_key])
        same(review["batch_preservation_fingerprint"], digest(validated["batch_preservation"]))
        string(review["review_reference"])
        stamp(review["reviewed_at"])
        _acknowledgements(review["risk_acknowledgements"], ROOT_RISKS)
        candidates = {c["pending_gsis_id"]: c for c in validated["candidates"]}
        decisions = ordered_decisions(review["decisions"])
        require(
            {d["pending_gsis_id"] for d in decisions} == set(candidates),
            "APPROVAL_DECISION_POPULATION",
        )
        for decision in decisions:
            exact(decision, DECISION_FIELDS)
            candidate = candidates[decision["pending_gsis_id"]]
            require(
                type(decision["decision"]) is str and decision["decision"] in DECISIONS,
                "APPROVAL_DECISION_INCOMPATIBLE",
            )
            same(decision["action"], candidate["action"])
            require(
                decision["decision"] in allowed_decisions(candidate["action"]),
                "APPROVAL_DECISION_INCOMPATIBLE",
            )
            string(decision["review_reference"])
            string(decision["review_basis"])
            same(decision["candidate_fingerprint"], digest(candidate))
            for key in (
                "affected_rows",
                "expected_before",
                "proposed_operations",
                "expected_mutation_counts",
            ):
                same(decision[key], candidate[key])
            same(decision["evidence_refs"], {k: candidate[k] for k in EVIDENCE_FIELDS})
            same(decision["dependency_refs"], candidate["dependency_results"])
            same(decision["expected_after_fingerprint"], digest(candidate["expected_after"]))
            same(
                decision["candidate_preservation_fingerprint"],
                digest(candidate["preservation_requirements"]),
            )
            _acknowledgements(
                decision["risk_acknowledgements"],
                risk_fields(candidate["action"], decision["decision"]),
            )
        if sealed:
            same(review["decisions"], decisions, "APPROVAL_DECISION_ORDER")
            sha(review["approval_fingerprint"])
            require(
                review["approval_fingerprint"] == approval_fingerprint(review),
                "APPROVAL_FINGERPRINT_MISMATCH",
            )
        review["decisions"] = decisions
        return validated, review
    except ApprovalValidationError:
        raise
    except (
        PlanValidationError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
    ) as exc:
        raise ApprovalValidationError() from exc


def _acknowledgements(value, names):
    exact(value, " ".join(names))
    require(all(item is True for item in value.values()), "APPROVAL_RISK_ACKNOWLEDGEMENT")


def validate_approval(plan, approval):
    """Return compact deterministic review evidence; eligibility never authorizes apply."""
    validated, review = check_review(plan, approval, sealed=True)
    decision_counts = {
        kind: sum(d["decision"] == kind for d in review["decisions"]) for kind in DECISIONS
    }
    action_counts = {
        kind: sum(c["action"] == kind for c in validated["candidates"])
        for kind in sorted(validated["counts"]["actions"])
    }
    mutating = sum(c["action"] in MUTATING for c in validated["candidates"])
    reasons = []
    if not validated["batch_status"]["complete_mutation_batch_eligible"]:
        reasons.append("PLAN_NOT_MUTATION_BATCH_ELIGIBLE")
    if not mutating:
        reasons.append("NO_MUTATING_CANDIDATES")
    if action_counts["BLOCK"]:
        reasons.append("BLOCKED_PLAN_CANDIDATES")
    if decision_counts["reject"]:
        reasons.append("REJECTED_CANDIDATES")
    if decision_counts["defer"]:
        reasons.append("DEFERRED_CANDIDATES")
    report = dict(
        **report_identity(),
        approval_fingerprint=review["approval_fingerprint"],
        plan_fingerprint=validated["plan_fingerprint"],
        discovery_fingerprint=validated["discovery_fingerprint"],
        source_id=validated["source_id"],
        selections=deepcopy(validated["selections"]),
        candidate_filter=deepcopy(validated["candidate_filter"]),
        scope_counts=deepcopy(validated["scope_counts"]),
        review_reference=review["review_reference"],
        reviewed_at=review["reviewed_at"],
        candidate_count=len(review["decisions"]),
        decision_counts=decision_counts,
        plan_action_counts=action_counts,
        validation_status="VALID_REVIEW_DATA",
        plan_semantics_validated=True,
        approval_manifest_validated=True,
        exact_plan_binding_verified=True,
        individual_decisions_consistent=True,
        review_coverage_status="COMPLETE",
        review_complete=not bool(decision_counts["defer"]),
        complete_batch_review_eligible=not bool(reasons),
        plan_proposed_mutation_counts=deepcopy(validated["expected_mutation_counts"]),
        source_counts=deepcopy(validated["counts"]["discovery"]),
        scope_unresolved_source_rows=validated["counts"]["scope_unresolved_source_rows"],
        blocking_review_reasons=sorted(reasons),
        **safety_and_limits(),
    )
    report["validation_fingerprint"] = validation_fingerprint(report)
    return report


def validate_validation_report(plan, approval, report):
    """Independently regenerate semantics instead of trusting an attacker-controlled hash."""
    expected = validate_approval(plan, approval)
    try:
        json_value(report)
        require(type(report) is dict)
        sha(report.get("validation_fingerprint"))
        require(
            report["validation_fingerprint"] == validation_fingerprint(report),
            "APPROVAL_REPORT_INVALID",
        )
        same(report, expected, "APPROVAL_REPORT_INVALID")
        return deepcopy(report)
    except ApprovalValidationError:
        raise
    except (PlanValidationError, ValueError, TypeError, KeyError, RecursionError) as exc:
        raise ApprovalValidationError("APPROVAL_REPORT_INVALID") from exc
