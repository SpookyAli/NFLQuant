"""Pure discovery-bound proposals, not executable remediation or authorization."""

from copy import deepcopy
from itertools import combinations

from .contracts import DISCOVERY, RESOLVER, ordered
from .discovery_validation import positive_blockers, validate_discovery
from .plan_contract import (
    BINDINGS,
    CONTRACT,
    DELTA_FIELDS,
    INTEGRITY,
    MAPPING,
    MUTATING,
    PLANNER,
    SAFETY,
    operation_delta,
    semantic_fingerprint,
    stamp,
    zero_delta,
)
from .plan_evidence import evidence_checked


def existing(player_id):
    return dict(kind="existing_player", player_id=player_id)


def symbolic(gsis):
    return dict(kind="new_player", logical_ref="new_player:gsis:" + gsis)


def decisions(report):
    """Original BLOCK is absorbing; all connected conflicting mutations are blocked."""
    evidence = evidence_checked(report)
    actions, blockers = {}, {}
    for candidate in report["candidates"]:
        key = candidate["pending_gsis_id"]
        blockers[key] = positive_blockers(report, candidate, evidence)
        actions[key] = "BLOCK" if blockers[key] else MAPPING[candidate["disposition"]]
    original_actions = {
        c["pending_gsis_id"]: MAPPING[c["disposition"]] for c in report["candidates"]
    }
    conflicts = conflict_inventory(report, original_actions)
    for conflict in conflicts:
        for key in conflict["candidates"]:
            if original_actions[key] in MUTATING:
                blockers[key] = sorted(set(blockers[key]) | {"PLANNER_CROSS_CANDIDATE_CONFLICT"})
    for key in actions:
        if blockers[key]:
            actions[key] = "BLOCK"
    return actions, blockers, conflicts


def conflict_inventory(report, actions):
    conflicts = []
    for left, right in combinations(
        sorted(report["candidates"], key=lambda c: c["pending_gsis_id"]), 2
    ):
        names = [left["pending_gsis_id"], right["pending_gsis_id"]]
        if not any(actions[name] in MUTATING for name in names):
            continue
        owners = sorted(set(left["canonical_ownership"]) & set(right["canonical_ownership"]))
        aliases = sorted(set(left["relevant_aliases"]) & set(right["relevant_aliases"]))
        identifiers = {
            k: sorted(
                set(left["investigated_identifiers"][k]) & set(right["investigated_identifiers"][k])
            )
            for k in ("gsis", "espn")
        }
        if owners or aliases or any(identifiers.values()):
            conflicts.append(
                dict(
                    code="PLANNER_CROSS_CANDIDATE_CONFLICT",
                    candidates=names,
                    shared_owners=owners,
                    shared_aliases=aliases,
                    shared_identifiers=identifiers,
                )
            )
    return ordered(conflicts)


def _candidate(report, original, action, blockers):
    inventory = report["evidence_inventory"]
    gsis = original["pending_gsis_id"]
    aliases = [
        deepcopy(a)
        for a in inventory["aliases"]
        if a["player_external_id"] in original["relevant_aliases"]
    ]
    players = [
        deepcopy(p)
        for p in inventory["players"]
        if p["player_id"] in original["canonical_ownership"]
    ]
    pending = next(
        (
            existing(a["player_id"])
            for a in aliases
            if a["namespace"] == "gsis" and a["external_id"] == gsis
        ),
        None,
    )
    before = dict(players=ordered(players), aliases=ordered(aliases), pending_owner=pending)
    after = dict(
        existing_players=ordered(players),
        new_players=[],
        aliases=[
            {**{k: v for k, v in a.items() if k != "player_id"}, "owner": existing(a["player_id"])}
            for a in aliases
        ],
        pending_owner=pending,
    )
    operations, transfer = [], None
    if action in MUTATING:
        destination = existing(original["canonical_ownership"][0])
        if action == "SPLIT_MISLINKED_IDENTITY":
            destination = symbolic(gsis)
            after["new_players"] = [destination]
            operations.append(dict(operation="CREATE_CANONICAL_PLAYER", destination=destination))
        operations.append(
            dict(
                operation="INSERT_GSIS_ALIAS",
                namespace="gsis",
                external_id=gsis,
                destination=destination,
            )
        )
        after["aliases"].append(dict(namespace="gsis", external_id=gsis, owner=destination))
        after["pending_owner"] = destination
        if action == "SPLIT_MISLINKED_IDENTITY":
            transfer = next(a for a in aliases if a["namespace"] == "espn")
            operations.append(
                dict(
                    operation="TRANSFER_ESPN_ALIAS",
                    expected_alias=transfer,
                    destination=destination,
                )
            )
            for alias in after["aliases"]:
                if alias.get("player_external_id") == transfer["player_external_id"]:
                    alias["owner"] = destination
    after["aliases"] = ordered(after["aliases"])
    return dict(
        **{
            k: deepcopy(original[k])
            for k in (
                "pending_gsis_id",
                "affected_rows",
                "source_appearance_refs",
                "investigated_identifiers",
                "canonical_ownership",
                "relevant_aliases",
                "crosswalk_evidence",
                "external_evidence_refs",
                "external_identity_record_refs",
                "dependency_results",
                "uncertainties",
            )
        },
        discovery_state=original["state"],
        discovery_disposition=original["disposition"],
        action=action,
        expected_before=before,
        expected_after=None if action == "BLOCK" else after,
        proposed_operations=operations,
        expected_mutation_counts=operation_delta(operations),
        preservation_requirements=dict(
            existing_player_rows=ordered(players),
            unchanged_alias_rows=ordered([a for a in aliases if a != transfer]),
            historical_gsis_aliases=ordered([a for a in aliases if a["namespace"] == "gsis"]),
            transferred_alias_identity=None
            if transfer is None
            else {k: v for k, v in transfer.items() if k != "player_id"},
            transferred_alias_expected_owner=None
            if transfer is None
            else existing(transfer["player_id"]),
            batch_preservation_reference="batch_preservation",
        ),
        discovery_blockers=deepcopy(original["blocking_reason_codes"]),
        planner_blockers=blockers,
        requires_operator_review=True,
        operationally_authorized=False,
    )


def summary(report, candidates):
    counts = {
        action: sum(c["action"] == action for c in candidates)
        for action in sorted(set(MAPPING.values()))
    }
    mutating = sum(c["action"] in MUTATING for c in candidates)
    blocked = counts["BLOCK"]
    delta = zero_delta()
    for candidate in candidates:
        for field in DELTA_FIELDS:
            delta[field] += operation_delta(candidate["proposed_operations"])[field]
    return (
        dict(
            discovery=deepcopy(report["counts"]),
            selected_candidates=len(candidates),
            proposed_mutating_candidates=mutating,
            non_mutating_candidates=len(candidates) - mutating - blocked,
            blocked_candidates=blocked,
            actions=counts,
            source_appearances_affected=sum(
                c["affected_rows"] for c in candidates if c["action"] in MUTATING
            ),
            scope_unresolved_source_rows=report["counts"]["unmapped_identified_rows"],
        ),
        delta,
        dict(
            planning_status="BLOCKED"
            if blocked
            else "REVIEW_REQUIRED"
            if mutating
            else "NON_MUTATING",
            complete_mutation_batch_eligible=bool(mutating and not blocked),
            operationally_authorized=False,
        ),
    )


def batch_preservation(report, candidates):
    """Partition recorded ownership once, after conflict handling fixes final operations."""
    transfers = [
        operation
        for candidate in candidates
        for operation in candidate["proposed_operations"]
        if operation["operation"] == "TRANSFER_ESPN_ALIAS"
    ]
    transferred_ids = {op["expected_alias"]["player_external_id"] for op in transfers}
    return dict(
        existing_player_rows=ordered(report["evidence_inventory"]["players"]),
        unchanged_alias_rows=ordered(
            [
                a
                for a in report["evidence_inventory"]["aliases"]
                if a["player_external_id"] not in transferred_ids
            ]
        ),
        transferred_alias_rows=ordered(
            [
                dict(expected_alias=op["expected_alias"], destination=op["destination"])
                for op in transfers
            ]
        ),
    )


def build_plan(discovery, *, created_at=None):
    """Deterministic transformation; the caller may supply an incidental creation clock."""
    report = validate_discovery(discovery)
    actions, blockers, conflicts = decisions(report)
    candidates = ordered(
        [
            _candidate(report, c, actions[c["pending_gsis_id"]], blockers[c["pending_gsis_id"]])
            for c in report["candidates"]
        ]
    )
    counts, delta, status = summary(report, candidates)
    plan = dict(
        contract_version=CONTRACT,
        resolver_version=RESOLVER,
        planner_version=PLANNER,
        discovery_contract_version=DISCOVERY,
        discovery_fingerprint=report["discovery_fingerprint"],
        **{k: deepcopy(report[k]) for k in BINDINGS},
        counts=counts,
        candidates=candidates,
        diagnostics=dict(discovery=deepcopy(report["diagnostics"]), planner=conflicts),
        expected_mutation_counts=delta,
        batch_preservation=batch_preservation(report, candidates),
        integrity_verification=deepcopy(INTEGRITY),
        safety=dict(SAFETY),
        created_at=stamp(report["created_at"] if created_at is None else created_at),
        batch_status=status,
        discovery_binding={k: v for k, v in report.items() if k != "created_at"},
    )
    plan["plan_fingerprint"] = semantic_fingerprint(plan, "plan_fingerprint")
    return plan
