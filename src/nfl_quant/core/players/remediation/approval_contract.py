"""Exact offline review identities, schemas, acknowledgements and semantic hashing."""

from copy import deepcopy

from .contracts import DISCOVERY, RESOLVER, canonical_json, digest
from .plan_contract import CONTRACT as PLAN_CONTRACT
from .plan_contract import MUTATING, PLANNER, PlanValidationError, json_value

APPROVAL = "player_identity_remediation_approval_v1"
VALIDATION = "player_identity_remediation_approval_validation_v1"
VALIDATOR = "player_identity_remediation_approval_validator_v1"
MAX_PLAN_BYTES = 128 * 1024 * 1024
MAX_REVIEW_BYTES = 64 * 1024 * 1024
DECISIONS = ("approve", "acknowledge", "reject", "defer")
ROOT_FIELDS = (
    "contract_version plan_contract_version resolver_version planner_version "
    "discovery_contract_version plan_fingerprint discovery_fingerprint "
    "source_snapshot_fingerprint external_evidence_fingerprint "
    "identity_state_fingerprint dependency_fingerprint source_id selections candidate_filter "
    "batch_preservation_fingerprint expected_mutation_counts review_reference reviewed_at "
    "risk_acknowledgements decisions approval_fingerprint"
)
DECISION_FIELDS = (
    "pending_gsis_id decision action review_reference review_basis candidate_fingerprint "
    "affected_rows "
    "expected_before proposed_operations evidence_refs dependency_refs risk_acknowledgements "
    "expected_after_fingerprint candidate_preservation_fingerprint expected_mutation_counts"
)
ROOT_BINDINGS = {
    "plan_contract_version": "contract_version",
    "resolver_version": "resolver_version",
    "planner_version": "planner_version",
    "discovery_contract_version": "discovery_contract_version",
    "plan_fingerprint": "plan_fingerprint",
    "discovery_fingerprint": "discovery_fingerprint",
    "source_snapshot_fingerprint": "source_snapshot_fingerprint",
    "external_evidence_fingerprint": "external_evidence_fingerprint",
    "identity_state_fingerprint": "identity_state_fingerprint",
    "dependency_fingerprint": "dependency_fingerprint",
    "source_id": "source_id",
    "selections": "selections",
    "candidate_filter": "candidate_filter",
    "expected_mutation_counts": "expected_mutation_counts",
}
EVIDENCE_FIELDS = ("crosswalk_evidence", "external_evidence_refs", "external_identity_record_refs")
ROOT_RISKS = (
    "acknowledge_offline_integrity_not_authentication",
    "acknowledge_no_operational_authorization",
)
ATTACH_RISKS = (
    "acknowledge_identity_attachment",
    "acknowledge_non_bitemporal_resolution",
    "acknowledge_inherited_evidence_and_source_limits",
    "acknowledge_fresh_revalidation_required",
)
SPLIT_RISKS = (
    "acknowledge_identity_ownership_change",
    "acknowledge_historical_gsis_preservation",
    "acknowledge_historical_source_conflicts",
    "acknowledge_non_bitemporal_resolution",
    "acknowledge_inherited_evidence_and_source_limits",
    "acknowledge_fresh_revalidation_required",
)
ROUTING_RISKS = (
    "acknowledge_separate_synchronization_approval",
    "acknowledge_residual_espn_duplicate_risk",
)
REPORT_SAFETY = dict(
    database_connections=0,
    database_mutations=0,
    identity_writer_lock_requested=False,
    operational_metadata_written=False,
    external_network_retrieval=False,
    operator_authenticated=False,
    fresh_source_state_verified=False,
    fresh_dependency_state_verified=False,
    original_evidence_bytes_reverified=False,
    evidence_authenticity_verified=False,
    factual_identity_verified=False,
    operationally_authorized=False,
    executable_instructions_generated=False,
    approved_subset_generated=False,
    decisions_generated=False,
)
LIMITATIONS = [
    "Review reference and reviewed_at are supplied assertions, not authenticated operator "
    "identity or proof of review time.",
    "Source/external fingerprints are inherited from the validated plan; original RAW membership "
    "and evidence bytes are not reverified.",
    "Checksums are not signatures, provider authenticity or factual identity verification.",
    "No fresh source, ownership or dependency state is verified; scoped preservation is not a "
    "complete current database inventory.",
    "Complete-batch review eligibility is offline consistency only; no operational execution "
    "or synchronization authorization.",
    "Future apply requires separately established authentication, resource/concurrency "
    "protection, exact revalidation and atomic audit/replay.",
]


class ApprovalValidationError(ValueError):
    """Safe, stable validation failure without echoing reviewer or source content."""

    def __init__(self, code="APPROVAL_SCHEMA_INVALID"):
        self.code = code
        super().__init__(code)


def require(condition, code="APPROVAL_SCHEMA_INVALID"):
    if not condition:
        raise ApprovalValidationError(code)


def same(actual, expected, code="APPROVAL_BINDING_MISMATCH"):
    require(canonical_json({"value": actual}) == canonical_json({"value": expected}), code)


def ordered_decisions(decisions):
    require(type(decisions) is list)
    seen = set()
    for decision in decisions:
        require(type(decision) is dict and type(decision.get("pending_gsis_id")) is str)
        key = decision["pending_gsis_id"]
        require(bool(key.strip()) and key not in seen, "APPROVAL_DECISION_POPULATION")
        seen.add(key)
    return sorted(decisions, key=lambda d: d["pending_gsis_id"])


def approval_fingerprint(approval):
    """Hash all semantic fields, ordering decisions only; this is not validation."""
    try:
        json_value(approval)
        require(type(approval) is dict)
        body = {k: v for k, v in approval.items() if k != "approval_fingerprint"}
        body["decisions"] = ordered_decisions(body["decisions"])
        return digest(body)
    except ApprovalValidationError:
        raise
    except (PlanValidationError, ValueError, TypeError, KeyError, RecursionError) as exc:
        raise ApprovalValidationError() from exc


def risk_fields(action, decision):
    if decision == "approve":
        return ATTACH_RISKS if action == "ATTACH_VERIFIED_GSIS" else SPLIT_RISKS
    if action == "ROUTE_TO_SYNCHRONIZATION" and decision == "acknowledge":
        return ROUTING_RISKS
    return ()


def validation_fingerprint(report):
    return digest({k: v for k, v in report.items() if k != "validation_fingerprint"})


def report_identity():
    return dict(
        contract_version=VALIDATION,
        validator_version=VALIDATOR,
        approval_contract_version=APPROVAL,
        plan_contract_version=PLAN_CONTRACT,
        resolver_version=RESOLVER,
        planner_version=PLANNER,
        discovery_contract_version=DISCOVERY,
    )


def safety_and_limits():
    return dict(safety=deepcopy(REPORT_SAFETY), verification_limitations=list(LIMITATIONS))


def allowed_decisions(action):
    return (
        {"approve", "reject", "defer"} if action in MUTATING else {"acknowledge", "reject", "defer"}
    )
