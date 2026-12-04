"""Explicit SYNTHETIC QA review content only; never operational historical decisions."""

from copy import deepcopy

from nfl_quant.core.players.remediation import discover
from nfl_quant.core.players.remediation.approval_contract import APPROVAL
from nfl_quant.core.players.remediation.contracts import digest
from nfl_quant.core.players.remediation.planner import build_plan

from .conftest import A, B, alias, data, make_manifest, raw, save
from .coverage_fixtures import CoverageEngine
from .planner_fixtures import integrated_report

ROOT_ACKS = {
    "acknowledge_offline_integrity_not_authentication": True,
    "acknowledge_no_operational_authorization": True,
}
ATTACH_ACKS = dict.fromkeys(
    (
        "acknowledge_identity_attachment",
        "acknowledge_non_bitemporal_resolution",
        "acknowledge_inherited_evidence_and_source_limits",
        "acknowledge_fresh_revalidation_required",
    ),
    True,
)
SPLIT_ACKS = dict.fromkeys(
    (
        "acknowledge_identity_ownership_change",
        "acknowledge_historical_gsis_preservation",
        "acknowledge_historical_source_conflicts",
        "acknowledge_non_bitemporal_resolution",
        "acknowledge_inherited_evidence_and_source_limits",
        "acknowledge_fresh_revalidation_required",
    ),
    True,
)
ROUTING_ACKS = dict.fromkeys(
    (
        "acknowledge_separate_synchronization_approval",
        "acknowledge_residual_espn_duplicate_risk",
    ),
    True,
)


def plan_for(tmp_path, scenario="attachment", *, subset=False):
    if scenario not in {"mixed_noop", "mixed_routing", "invalid_block"}:
        return build_plan(integrated_report(tmp_path, scenario, subset=subset))
    engine = CoverageEngine()
    if scenario == "invalid_block":
        engine.inputs = data([raw("invalid-gsis")])
        path, _ = make_manifest(tmp_path)
        candidates = ["invalid-gsis"]
    else:
        engine.inputs = data([raw(A, index=1), raw(B, index=2)])
        engine.inputs["players"], engine.inputs["mappings"] = [7], [alias("espn", "123")]
        records = [dict(gsis_id=A, espn_id="123"), dict(gsis_id=B, espn_id="456")]
        if scenario == "mixed_routing":
            records[1] = dict(
                gsis_id=B, investigation_complete=True, no_additional_identity_conflict_found=True
            )
        else:
            engine.inputs["players"].append(8)
            engine.inputs["mappings"].extend([alias("espn", "456", 8, 2), alias("gsis", B, 8, 3)])
        path, manifest = make_manifest(tmp_path, records=records)
        claim = deepcopy(manifest["claims"][0])
        claim.update(
            claim_id="second",
            applicable_identifiers=dict(gsis=[B], espn=["456"] if scenario == "mixed_noop" else []),
            claim_type="GSIS_ESPN_PAIR"
            if scenario == "mixed_noop"
            else "NO_ADDITIONAL_IDENTITY_CONFLICT_FOUND",
        )
        claim["evidence_refs"][0].update(
            record_locator="/1", selected_fields=records[1], record_fingerprint=digest(records[1])
        )
        manifest["claims"].append(claim)
        save(path, manifest)
        candidates = [A, B]
    report = discover(
        engine,
        source_id=1,
        selections=[dict(season=2024, ingestion_run_id=53)],
        candidate_ids=candidates,
        evidence_manifest=path,
    )
    return build_plan(report)


def authored_review(plan, choices=None):
    """All choices/provenance are explicitly synthetic fixture authoring, outside production."""
    choices = {} if choices is None else choices
    decisions = []
    for candidate in plan["candidates"]:
        action = candidate["action"]
        choice = choices.get(
            candidate["pending_gsis_id"],
            "approve"
            if action in {"ATTACH_VERIFIED_GSIS", "SPLIT_MISLINKED_IDENTITY"}
            else "acknowledge",
        )
        risks = {}
        if choice == "approve":
            risks = ATTACH_ACKS if action == "ATTACH_VERIFIED_GSIS" else SPLIT_ACKS
        elif choice == "acknowledge" and action == "ROUTE_TO_SYNCHRONIZATION":
            risks = ROUTING_ACKS
        decisions.append(
            dict(
                pending_gsis_id=candidate["pending_gsis_id"],
                decision=choice,
                action=action,
                review_reference="SYNTHETIC_QA_ITEM_NOT_OPERATOR_REVIEW",
                review_basis="Synthetic contract regression only; no factual identity approval.",
                candidate_fingerprint=digest(candidate),
                affected_rows=candidate["affected_rows"],
                expected_before=deepcopy(candidate["expected_before"]),
                proposed_operations=deepcopy(candidate["proposed_operations"]),
                evidence_refs={
                    k: deepcopy(candidate[k])
                    for k in (
                        "crosswalk_evidence",
                        "external_evidence_refs",
                        "external_identity_record_refs",
                    )
                },
                dependency_refs=deepcopy(candidate["dependency_results"]),
                risk_acknowledgements=deepcopy(risks),
                expected_after_fingerprint=digest(candidate["expected_after"]),
                candidate_preservation_fingerprint=digest(candidate["preservation_requirements"]),
                expected_mutation_counts=deepcopy(candidate["expected_mutation_counts"]),
            )
        )
    return dict(
        contract_version=APPROVAL,
        plan_contract_version=plan["contract_version"],
        resolver_version=plan["resolver_version"],
        planner_version=plan["planner_version"],
        discovery_contract_version=plan["discovery_contract_version"],
        plan_fingerprint=plan["plan_fingerprint"],
        discovery_fingerprint=plan["discovery_fingerprint"],
        source_snapshot_fingerprint=plan["source_snapshot_fingerprint"],
        external_evidence_fingerprint=plan["external_evidence_fingerprint"],
        identity_state_fingerprint=plan["identity_state_fingerprint"],
        dependency_fingerprint=plan["dependency_fingerprint"],
        source_id=plan["source_id"],
        selections=deepcopy(plan["selections"]),
        candidate_filter=deepcopy(plan["candidate_filter"]),
        batch_preservation_fingerprint=digest(plan["batch_preservation"]),
        expected_mutation_counts=deepcopy(plan["expected_mutation_counts"]),
        review_reference="SYNTHETIC_QA_NOT_OPERATOR_REVIEW",
        reviewed_at="2026-12-03T12:00:00+00:00",
        risk_acknowledgements=dict(ROOT_ACKS),
        decisions=decisions,
    )
