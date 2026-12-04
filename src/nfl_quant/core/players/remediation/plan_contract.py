"""Offline planner identities, strict scalar contracts and semantic hashing."""

import math
import re
from datetime import datetime

from .contracts import DISCOVERY, RESOLVER, digest

CONTRACT = "player_identity_remediation_v1"
PLANNER = "player_identity_remediation_planner_v1"
MAX_INPUT_BYTES = 32 * 1024 * 1024
MAX_CANDIDATES = 512
MAX_EXPANDED_IDENTITY_BYTES = 16 * 1024 * 1024
MAX_ITEMS = 100000
MAX_DEPTH = 32
ACTIONS = frozenset(
    "NO_OP ROUTE_TO_SYNCHRONIZATION ATTACH_VERIFIED_GSIS SPLIT_MISLINKED_IDENTITY BLOCK".split()
)
MAPPING = {
    "NO_OP": "NO_OP",
    "ROUTE_TO_SYNCHRONIZATION": "ROUTE_TO_SYNCHRONIZATION",
    "POTENTIAL_ATTACH_VERIFIED_GSIS": "ATTACH_VERIFIED_GSIS",
    "POTENTIAL_SPLIT_MISLINKED_IDENTITY": "SPLIT_MISLINKED_IDENTITY",
    "BLOCK": "BLOCK",
}
MUTATING = frozenset({"ATTACH_VERIFIED_GSIS", "SPLIT_MISLINKED_IDENTITY"})
DELTA_FIELDS = (
    "canonical_players_created",
    "gsis_links_inserted",
    "espn_ownership_transfers",
    "canonical_players_deleted",
    "alias_rows_deleted",
    "historical_gsis_transfers",
    "raw_records_modified",
)
PLAN_CODES = frozenset(
    {
        "PLANNER_DISCOVERY_POSITIVE_UNSUPPORTED",
        "PLANNER_DEPENDENCY_UNVERIFIED",
        "PLANNER_SCOPE_UNVERIFIED",
        "PLANNER_CROSS_CANDIDATE_CONFLICT",
    }
)
SAFETY = dict(
    database_connections_requested=False,
    database_mutations_requested=False,
    identity_writer_lock_requested=False,
    operational_metadata_written=False,
    external_network_retrieval=False,
    approval_generated=False,
    executable_plan_generated=False,
    operationally_authorized=False,
)
INTEGRITY = dict(
    independently_verified=[
        "discovery_fingerprint",
        "identity_state_fingerprint",
        "dependency_fingerprint",
        "digest_keyed_references",
        "matching_pbp_evidence_fingerprints",
        "compact_reference_consistency",
    ],
    inherited_fingerprints=["source_snapshot_fingerprint", "external_evidence_fingerprint"],
    original_evidence_bytes_reverified=False,
    source_records_reverified=False,
    live_database_state_reverified=False,
    authenticity_verified=False,
    authorization_verified=False,
)
BINDINGS = (
    "source_id",
    "selections",
    "candidate_filter",
    "source_snapshot_fingerprint",
    "external_evidence_fingerprint",
    "identity_state_fingerprint",
    "dependency_fingerprint",
    "scope_counts",
)
REPORT_FIELDS = (
    "contract_version resolver_version created_at source_id selections candidate_filter "
    "source_snapshot_fingerprint external_evidence_fingerprint identity_state_fingerprint "
    "dependency_fingerprint scope_counts counts candidates diagnostics coverage evidence_inventory "
    "safety discovery_fingerprint"
)
CANDIDATE_FIELDS = (
    "pending_gsis_id affected_rows source_appearance_refs investigated_identifiers "
    "canonical_ownership relevant_aliases crosswalk_evidence external_evidence_refs "
    "external_identity_record_refs dependency_results state disposition blocking_reason_codes "
    "evidence_status dependency_status uncertainties "
    "requires_operator_review operationally_authorized"
)
PLAN_FIELDS = (
    "contract_version resolver_version planner_version discovery_contract_version "
    "discovery_fingerprint source_id selections candidate_filter source_snapshot_fingerprint "
    "external_evidence_fingerprint identity_state_fingerprint dependency_fingerprint scope_counts "
    "counts candidates diagnostics expected_mutation_counts integrity_verification safety "
    "created_at plan_fingerprint discovery_binding batch_status batch_preservation"
)
PLAN_CANDIDATE_FIELDS = (
    "pending_gsis_id affected_rows source_appearance_refs discovery_state discovery_disposition "
    "action investigated_identifiers canonical_ownership relevant_aliases crosswalk_evidence "
    "external_evidence_refs external_identity_record_refs dependency_results expected_before "
    "expected_after proposed_operations expected_mutation_counts preservation_requirements "
    "discovery_blockers planner_blockers uncertainties "
    "requires_operator_review operationally_authorized"
)


class PlanValidationError(ValueError):
    """Stable safe error code; never echo evidence or configuration contents."""

    def __init__(self, code="INVALID_DISCOVERY"):
        self.code = code
        super().__init__(code)


def check(condition, code="INVALID_DISCOVERY"):
    if not condition:
        raise PlanValidationError(code)


def exact(value, names, optional=""):
    required = set(names.split())
    check(type(value) is dict and required <= value.keys() <= required | set(optional.split()))


def integer(value, minimum=0):
    check(type(value) is int and value >= minimum)
    return value


def string(value):
    check(type(value) is str and bool(value.strip()))
    return value


def stamp(value):
    string(value)
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise PlanValidationError() from exc
    check(parsed.tzinfo is not None and parsed.utcoffset() is not None)
    return value


def sha(value):
    check(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None)
    return value


def sequence(value):
    check(type(value) is list and len(value) <= MAX_ITEMS)
    return value


def unique(value, validator=string):
    for item in sequence(value):
        validator(item)
    check(len(set(value)) == len(value))
    return value


def ids(value):
    exact(value, "gsis espn")
    unique(value["gsis"])
    unique(value["espn"])
    for item in value["espn"]:
        check(re.fullmatch(r"[0-9]+", item) is not None and int(item) > 0)


def json_value(value, depth=0, budget=None):
    """Bound pure Python inputs too; JSON-shaped values only, no coercion."""
    budget = [2000000] if budget is None else budget
    budget[0] -= 1
    check(depth <= MAX_DEPTH and budget[0] >= 0)
    check(type(value) in {dict, list, str, int, float, bool, type(None)})
    if type(value) is float:
        check(math.isfinite(value))
    if type(value) is dict:
        check(all(type(k) is str for k in value))
        children = value.values()
    elif type(value) is list:
        sequence(value)
        children = value
    else:
        return
    for item in children:
        json_value(item, depth + 1, budget)


def semantic_fingerprint(value, field):
    return digest({k: v for k, v in value.items() if k not in {"created_at", field}})


def zero_delta():
    return dict.fromkeys(DELTA_FIELDS, 0)


def operation_delta(operations):
    result = zero_delta()
    fields = {
        "CREATE_CANONICAL_PLAYER": "canonical_players_created",
        "INSERT_GSIS_ALIAS": "gsis_links_inserted",
        "TRANSFER_ESPN_ALIAS": "espn_ownership_transfers",
    }
    for operation in operations:
        check(operation.get("operation") in fields, "INVALID_PLAN")
        result[fields[operation["operation"]]] += 1
    return result


def versions(value):
    check(value["contract_version"] == CONTRACT and value["resolver_version"] == RESOLVER)
    check(value["planner_version"] == PLANNER and value["discovery_contract_version"] == DISCOVERY)
