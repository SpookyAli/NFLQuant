"""Strict structural checks must reject inconsistent input even after correct rehashing."""

from copy import deepcopy

import pytest

from nfl_quant.core.players.remediation.discovery_validation import validate_discovery
from nfl_quant.core.players.remediation.plan_contract import PlanValidationError
from nfl_quant.core.players.remediation.planner import build_plan

from .conftest import A
from .planner_fixtures import integrated_report, rehash


def assign(value, path, replacement):
    for key in path[:-1]:
        value = value[key]
    value[path[-1]] = replacement


@pytest.mark.parametrize(
    "path,value",
    [
        (("contract_version",), "other"),
        (("resolver_version",), "other"),
        (("source_id",), True),
        (("source_id",), 1.0),
        (("source_id",), "1"),
        (("created_at",), "2026-12-03"),
        (("selections", 0, "ingestion_run_id"), True),
        (("selections", 0, "season"), 0),
        (("candidate_filter",), []),
        (("candidate_filter",), [A, A]),
        (("candidate_filter",), ["00-9999999"]),
        (("candidates",), []),
        (("candidates", 0, "affected_rows"), True),
        (("candidates", 0, "affected_rows"), 2),
        (("candidates", 0, "canonical_ownership"), [999]),
        (("candidates", 0, "relevant_aliases"), [999]),
        (("candidates", 0, "external_evidence_refs"), ["f" * 64]),
        (("candidates", 0, "external_identity_record_refs"), ["f" * 64]),
        (("candidates", 0, "crosswalk_evidence"), ["f" * 64]),
        (("candidates", 0, "dependency_results", "relational_refs"), ["f" * 64]),
        (("candidates", 0, "investigated_identifiers", "espn"), []),
        (("candidates", 0, "source_appearance_refs", 0, "ingestion_run_id"), 99),
        (("candidates", 0, "source_appearance_refs", 0, "season"), 2025),
        (("candidates", 0, "source_appearance_refs", 0, "raw_player_stats_id"), True),
        (("candidates", 0, "source_appearance_refs", 0, "observed_at"), "bad"),
        (("candidates", 0, "source_appearance_refs", 0, "source_record_hash"), "x" * 64),
        (("candidates", 0, "requires_operator_review"), False),
        (("candidates", 0, "operationally_authorized"), True),
        (("counts", "source_rows"), 99),
        (("counts", "selected_candidates"), True),
        (("counts", "unmapped_identified_rows"), -1),
        (("counts", "signed_zero_compatibility_rows"), 2),
        (("scope_counts", 0, "unmapped_rows"), 0),
        (("scope_counts", 0, "source_rows"), True),
        (("evidence_inventory", "aliases", 0, "player_external_id"), True),
        (("evidence_inventory", "aliases", 0, "player_id"), 999),
        (("evidence_inventory", "players"), []),
        (("safety", "canonical_players_created"), False),
        (("safety", "approval_generated"), True),
        (("safety", "operationally_authorized"), True),
        (("safety", "database_mutations_requested"), True),
    ],
)
def test_rehashed_inconsistent_discovery_is_rejected(tmp_path, path, value):
    report = integrated_report(tmp_path)
    assign(report, path, value)
    rehash(report, identity=True, dependency=True)
    with pytest.raises(PlanValidationError):
        validate_discovery(report)


@pytest.mark.parametrize("area", ["root", "candidate", "counts", "alias", "coverage", "projection"])
def test_unexpected_contract_fields_are_rejected(tmp_path, area):
    report = integrated_report(tmp_path)
    targets = dict(
        root=report,
        candidate=report["candidates"][0],
        counts=report["counts"],
        alias=report["evidence_inventory"]["aliases"][0],
        coverage=report["coverage"],
        projection=next(iter(report["evidence_inventory"]["identity_records"].values()))[
            "identity_projection"
        ],
    )
    targets[area]["unexpected"] = "value"
    rehash(report, identity=True, dependency=True)
    with pytest.raises(PlanValidationError):
        validate_discovery(report)


@pytest.mark.parametrize("population", ["candidates", "aliases", "players", "appearances"])
def test_duplicates_cannot_hide_in_inventory_or_membership(tmp_path, population):
    report = integrated_report(tmp_path)
    if population == "candidates":
        target = report["candidates"]
    elif population == "appearances":
        target = report["candidates"][0]["source_appearance_refs"]
        report["candidates"][0]["affected_rows"] += 1
    else:
        target = report["evidence_inventory"][population]
    target.append(deepcopy(target[0]))
    rehash(report, identity=True)
    with pytest.raises(PlanValidationError):
        validate_discovery(report)


@pytest.mark.parametrize(
    "field", ["discovery_fingerprint", "identity_state_fingerprint", "dependency_fingerprint"]
)
def test_fingerprints_are_independently_checked(tmp_path, field):
    report = integrated_report(tmp_path)
    report[field] = "f" * 64
    if field != "discovery_fingerprint":
        rehash(report)
    with pytest.raises(PlanValidationError):
        validate_discovery(report)


@pytest.mark.parametrize(
    "change",
    ["record_digest", "record_identity", "projection", "claim_reference", "category", "locator"],
)
def test_compact_evidence_binding_is_verified(tmp_path, change):
    report = integrated_report(tmp_path)
    inventory = report["evidence_inventory"]
    entry = next(iter(inventory["records"].values()))
    record = next(iter(inventory["identity_records"].values()))
    if change == "record_digest":
        entry["reference"]["record_fingerprint"] = "f" * 64
    elif change == "record_identity":
        entry["record_identity"] = "f" * 64
    elif change == "projection":
        record["identity_projection"]["identifier_states"]["gsis_id"] = "NULL"
    elif change == "claim_reference":
        inventory["external"]["claims"][0]["evidence_refs"] = ["f" * 64]
    elif change == "category":
        entry["evidence_category"] = "E6"
    else:
        entry["reference"]["record_locator"] = True
    rehash(report)
    with pytest.raises(PlanValidationError):
        validate_discovery(report)


@pytest.mark.parametrize("change", ["support", "roots", "path", "nonempty", "shape", "dangling"])
def test_incomplete_or_forged_dependency_proofs_are_rejected(tmp_path, change):
    report = integrated_report(tmp_path)
    deps = report["coverage"]["verified_relational_dependencies"]
    proof = next(d for d in deps if d["coverage_status"] == "PROVEN_UNREACHABLE")
    if change == "support":
        proof["supporting_dependency_refs"] = []
    elif change == "dangling":
        proof["supporting_dependency_refs"] = ["f" * 64]
    elif change == "roots":
        proof["root_identity_scope"]["player_ids"] = []
    elif change == "path":
        proof["dependency_path"] = [["core.player", "made_up"]]
    elif change == "nonempty":
        parent = next(d for d in deps if d["referencing_table"] == "player_game_stats_version")
        parent["counts"][0]["matching_rows"] = 1
    else:
        proof["referenced_columns"] = ["other"]
    rehash(report, dependency=True)
    with pytest.raises(PlanValidationError):
        validate_discovery(report)


def test_legitimate_blocked_invalid_identifier_remains_representable(tmp_path):
    report = integrated_report(tmp_path, "mixed")
    candidate = report["candidates"][0]
    old = candidate["pending_gsis_id"]
    candidate["pending_gsis_id"] = "invalid-gsis"
    candidate["investigated_identifiers"]["gsis"].append("invalid-gsis")
    candidate["state"], candidate["disposition"] = "invalid_identifier", "BLOCK"
    candidate["blocking_reason_codes"] = ["INVALID_IDENTIFIER"]
    # Incomplete crosswalk scope honestly records the absence of a complete closure.
    report["coverage"]["crosswalk_scope_complete"] = False
    report["candidate_filter"] = [
        "invalid-gsis" if g == old else g for g in report["candidate_filter"]
    ]
    report["counts"]["blocked_candidates"] = sum(
        c["disposition"] == "BLOCK" for c in report["candidates"]
    )
    rehash(report, dependency=True)
    plan = build_plan(report)
    result = next(c for c in plan["candidates"] if c["pending_gsis_id"] == "invalid-gsis")
    assert result["action"] == "BLOCK" and not result["proposed_operations"]


@pytest.mark.parametrize("bound", ["MAX_CANDIDATES", "MAX_EXPANDED_IDENTITY_BYTES"])
def test_planner_expansion_limits_fail_closed_before_proposal_creation(
    tmp_path, monkeypatch, bound
):
    from nfl_quant.core.players.remediation import discovery_validation

    report = integrated_report(tmp_path)
    monkeypatch.setattr(discovery_validation, bound, 0)
    with pytest.raises(PlanValidationError, match="PLANNER_INPUT_LIMIT"):
        build_plan(report)


def test_partial_crosswalk_inventory_is_not_treated_as_complete_ownership(tmp_path):
    report = integrated_report(tmp_path)
    report["coverage"]["crosswalk_scope_complete"] = False
    dependency = next(
        d
        for d in report["coverage"]["verified_relational_dependencies"]
        if d["category"] == "identity_dependency_rows"
    )
    dependency["counts"][0]["matching_rows"] += 1
    rehash(report, dependency=True)
    plan = build_plan(report)
    assert plan["candidates"][0]["action"] == "BLOCK"
    assert "PLANNER_SCOPE_UNVERIFIED" in plan["candidates"][0]["planner_blockers"]
    assert not any(plan["expected_mutation_counts"].values())


def test_immutable_source_version_cannot_change_between_observation_memberships(tmp_path):
    report = integrated_report(tmp_path, appearances=2)
    candidate = report["candidates"][0]
    second = candidate["source_appearance_refs"][1]
    second.update(season=2025, ingestion_run_id=54)
    report["selections"].append(dict(season=2025, ingestion_run_id=54))
    report["scope_counts"][0].update(source_rows=1, unmapped_rows=1)
    report["scope_counts"].append(
        dict(
            season=2025,
            ingestion_run_id=54,
            source_rows=1,
            already_mapped_rows=0,
            unmapped_rows=1,
            anonymous_rows=0,
        )
    )
    pbp = next(s for s in report["coverage"]["raw_identifier_surfaces"] if "contract_version" in s)
    pbp.update(
        coverage_status="UNKNOWN",
        complete=False,
        counts_complete=False,
        matching_rows=None,
        eligible_evidence_rows=None,
        diagnostics=["PBP_REQUIRED_SEASON_MISSING"],
    )
    report["coverage"]["unresolved_dependency_surfaces"].append(pbp["surface"])
    candidate.update(
        disposition="BLOCK",
        state="dependency_conflict",
        dependency_status="UNKNOWN",
        blocking_reason_codes=["DEPENDENCY_SCOPE_UNKNOWN"],
    )
    report["counts"]["blocked_candidates"] = 1
    rehash(report, dependency=True)
    validate_discovery(report)
    second["raw_player_stats_id"] = candidate["source_appearance_refs"][0]["raw_player_stats_id"]
    rehash(report)
    with pytest.raises(PlanValidationError):
        validate_discovery(report)
