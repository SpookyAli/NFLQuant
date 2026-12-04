"""Independent symbolic operation replay and exact discovery-to-plan verification."""

from copy import deepcopy

from .contracts import canonical_json, ordered
from .discovery_validation import validate_discovery
from .plan_contract import (
    BINDINGS,
    INTEGRITY,
    MUTATING,
    PLAN_CANDIDATE_FIELDS,
    PLAN_FIELDS,
    SAFETY,
    PlanValidationError,
    check,
    exact,
    json_value,
    operation_delta,
    semantic_fingerprint,
    sha,
    stamp,
    versions,
    zero_delta,
)
from .planner import decisions


def same(actual, expected):
    # Python equality conflates bool/int/float. Canonical JSON equality does not.
    check(canonical_json({"value": actual}) == canonical_json({"value": expected}), "INVALID_PLAN")


def validate_plan(plan, discovery=None):
    """Validate even a correctly rehashed artifact without trusting its supplied totals."""
    try:
        json_value(plan)
        exact(plan, PLAN_FIELDS)
        versions(plan)
        stamp(plan["created_at"])
        sha(plan["plan_fingerprint"])
        check(
            plan["plan_fingerprint"] == semantic_fingerprint(plan, "plan_fingerprint"),
            "PLAN_FINGERPRINT_MISMATCH",
        )
        binding = plan["discovery_binding"]
        check(type(binding) is dict and "created_at" not in binding)
        report = validate_discovery(dict(binding, created_at=plan["created_at"]))
        if discovery is not None:
            supplied = validate_discovery(discovery)
            same(binding, {k: v for k, v in supplied.items() if k != "created_at"})
        same(plan["discovery_fingerprint"], report["discovery_fingerprint"])
        for key in BINDINGS:
            same(plan[key], report[key])
        same(plan["safety"], SAFETY)
        same(plan["integrity_verification"], INTEGRITY)
        actions, blockers, conflicts = decisions(report)
        originals = {c["pending_gsis_id"]: c for c in report["candidates"]}
        check(type(plan["candidates"]) is list)
        check(len(plan["candidates"]) == len(originals))
        seen = set()
        for candidate in plan["candidates"]:
            exact(candidate, PLAN_CANDIDATE_FIELDS)
            gsis = candidate["pending_gsis_id"]
            check(type(gsis) is str and gsis in originals and gsis not in seen)
            seen.add(gsis)
            original = originals[gsis]
            same(candidate["action"], actions[gsis])
            same(candidate["planner_blockers"], blockers[gsis])
            same(candidate["discovery_state"], original["state"])
            same(candidate["discovery_disposition"], original["disposition"])
            same(candidate["discovery_blockers"], original["blocking_reason_codes"])
            for key in (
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
            ):
                same(candidate[key], original[key])
            check(
                candidate["requires_operator_review"] is True
                and candidate["operationally_authorized"] is False
            )
            _validate_candidate(candidate, report)
        _validate_batch_preservation(plan, report)
        same(plan["diagnostics"], dict(discovery=report["diagnostics"], planner=conflicts))
        _validate_totals(plan, report)
        return deepcopy(plan)
    except PlanValidationError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError) as exc:
        raise PlanValidationError("INVALID_PLAN") from exc


def _validate_candidate(candidate, report):
    inventory = report["evidence_inventory"]
    aliases = ordered(
        [
            a
            for a in inventory["aliases"]
            if a["player_external_id"] in candidate["relevant_aliases"]
        ]
    )
    players = ordered(
        [p for p in inventory["players"] if p["player_id"] in candidate["canonical_ownership"]]
    )
    gsis, action = candidate["pending_gsis_id"], candidate["action"]
    direct = [a for a in aliases if a["namespace"] == "gsis" and a["external_id"] == gsis]
    pending_owner = (
        None if not direct else dict(kind="existing_player", player_id=direct[0]["player_id"])
    )
    same(
        candidate["expected_before"],
        dict(players=players, aliases=aliases, pending_owner=pending_owner),
    )
    operations = candidate["proposed_operations"]
    check(type(operations) is list)
    expected_kinds = {
        "NO_OP": [],
        "ROUTE_TO_SYNCHRONIZATION": [],
        "BLOCK": [],
        "ATTACH_VERIFIED_GSIS": ["INSERT_GSIS_ALIAS"],
        "SPLIT_MISLINKED_IDENTITY": [
            "CREATE_CANONICAL_PLAYER",
            "INSERT_GSIS_ALIAS",
            "TRANSFER_ESPN_ALIAS",
        ],
    }
    same([o["operation"] for o in operations], expected_kinds[action])
    after_aliases = [
        {
            **{k: v for k, v in a.items() if k != "player_id"},
            "owner": dict(kind="existing_player", player_id=a["player_id"]),
        }
        for a in aliases
    ]
    new_players, transfer = [], None
    if action in MUTATING:
        check(not direct and len(players) == 1)
        espn = [a for a in aliases if a["namespace"] == "espn"]
        historical = [a for a in aliases if a["namespace"] == "gsis"]
        check(len(espn) == 1 and espn[0]["player_id"] == players[0]["player_id"])
        check(len(historical) == (1 if action == "SPLIT_MISLINKED_IDENTITY" else 0))
        destination = dict(kind="existing_player", player_id=players[0]["player_id"])
        if action == "SPLIT_MISLINKED_IDENTITY":
            destination = dict(kind="new_player", logical_ref="new_player:gsis:" + gsis)
            check(historical[0]["external_id"] != gsis)
    for operation in operations:
        kind = operation["operation"]
        if kind == "CREATE_CANONICAL_PLAYER":
            exact(operation, "operation destination")
            same(operation["destination"], destination)
            new_players.append(deepcopy(destination))
        elif kind == "INSERT_GSIS_ALIAS":
            exact(operation, "operation namespace external_id destination")
            same(
                operation,
                dict(operation=kind, namespace="gsis", external_id=gsis, destination=destination),
            )
            after_aliases.append(dict(namespace="gsis", external_id=gsis, owner=destination))
            pending_owner = destination
        else:
            exact(operation, "operation expected_alias destination")
            transfer = espn[0]
            same(operation["expected_alias"], transfer)
            same(operation["destination"], destination)
            for alias in after_aliases:
                if alias.get("player_external_id") == transfer["player_external_id"]:
                    alias["owner"] = destination
    if action == "BLOCK":
        check(candidate["expected_after"] is None)
    else:
        same(
            candidate["expected_after"],
            dict(
                existing_players=players,
                new_players=new_players,
                aliases=ordered(after_aliases),
                pending_owner=pending_owner,
            ),
        )
        cardinality = set()
        for alias in after_aliases:
            key = canonical_json(alias["owner"]), alias["namespace"]
            check(key not in cardinality)
            cardinality.add(key)
    same(candidate["expected_mutation_counts"], operation_delta(operations))
    same(
        candidate["preservation_requirements"],
        dict(
            existing_player_rows=players,
            unchanged_alias_rows=ordered([a for a in aliases if a != transfer]),
            historical_gsis_aliases=ordered([a for a in aliases if a["namespace"] == "gsis"]),
            transferred_alias_identity=None
            if transfer is None
            else {k: v for k, v in transfer.items() if k != "player_id"},
            transferred_alias_expected_owner=None
            if transfer is None
            else dict(kind="existing_player", player_id=transfer["player_id"]),
            batch_preservation_reference="batch_preservation",
        ),
    )


def _validate_batch_preservation(plan, report):
    # Candidate operations have already passed independent symbolic replay. Derive
    # the partition here, without using the builder or supplied preservation lists.
    inventory = report["evidence_inventory"]
    aliases = {a["player_external_id"]: a for a in inventory["aliases"]}
    transfers = {}
    for candidate in plan["candidates"]:
        for operation in candidate["proposed_operations"]:
            if operation["operation"] != "TRANSFER_ESPN_ALIAS":
                continue
            check(candidate["action"] == "SPLIT_MISLINKED_IDENTITY", "INVALID_PLAN")
            alias = operation["expected_alias"]
            key = alias["player_external_id"]
            check(
                key in aliases and key not in transfers and alias["namespace"] == "espn",
                "INVALID_PLAN",
            )
            same(alias, aliases[key])
            transfers[key] = dict(expected_alias=alias, destination=operation["destination"])
    unchanged = [a for key, a in aliases.items() if key not in transfers]
    same(
        plan["batch_preservation"],
        dict(
            existing_player_rows=ordered(inventory["players"]),
            unchanged_alias_rows=ordered(unchanged),
            transferred_alias_rows=ordered(list(transfers.values())),
        ),
    )


def _validate_totals(plan, report):
    candidates = plan["candidates"]
    populations = dict.fromkeys(
        (
            "NO_OP",
            "ROUTE_TO_SYNCHRONIZATION",
            "ATTACH_VERIFIED_GSIS",
            "SPLIT_MISLINKED_IDENTITY",
            "BLOCK",
        ),
        0,
    )
    delta = zero_delta()
    affected, mutating = 0, 0
    for candidate in candidates:
        populations[candidate["action"]] += 1
        if candidate["action"] in MUTATING:
            affected += candidate["affected_rows"]
            mutating += 1
        for field, value in operation_delta(candidate["proposed_operations"]).items():
            delta[field] += value
    blocked = populations["BLOCK"]
    same(
        plan["counts"],
        dict(
            discovery=report["counts"],
            selected_candidates=len(candidates),
            proposed_mutating_candidates=mutating,
            non_mutating_candidates=len(candidates) - mutating - blocked,
            blocked_candidates=blocked,
            actions=populations,
            source_appearances_affected=affected,
            scope_unresolved_source_rows=report["counts"]["unmapped_identified_rows"],
        ),
    )
    same(plan["expected_mutation_counts"], delta)
    same(
        plan["batch_status"],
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
