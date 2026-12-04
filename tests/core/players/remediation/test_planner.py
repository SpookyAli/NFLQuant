"""Offline positive acceptance, exact deltas, conflicts and deterministic fingerprints."""

from copy import deepcopy

import pytest

from nfl_quant.core.players.remediation.plan_contract import MUTATING
from nfl_quant.core.players.remediation.plan_validation import validate_plan
from nfl_quant.core.players.remediation.planner import build_plan

from .planner_fixtures import integrated_report, rehash


@pytest.mark.parametrize(
    "scenario,action,delta",
    [
        ("attachment", "ATTACH_VERIFIED_GSIS", (0, 1, 0)),
        ("depth", "ATTACH_VERIFIED_GSIS", (0, 1, 0)),
        ("split", "SPLIT_MISLINKED_IDENTITY", (1, 1, 1)),
        ("resolved", "NO_OP", (0, 0, 0)),
        ("routing", "ROUTE_TO_SYNCHRONIZATION", (0, 0, 0)),
    ],
)
def test_integrated_supported_actions(tmp_path, scenario, action, delta):
    report = integrated_report(tmp_path, scenario)
    before = deepcopy(report)
    plan = build_plan(report)
    assert report == before
    assert plan["candidates"][0]["action"] == action
    counts = plan["expected_mutation_counts"]
    assert (
        tuple(
            counts[k]
            for k in (
                "canonical_players_created",
                "gsis_links_inserted",
                "espn_ownership_transfers",
            )
        )
        == delta
    )
    assert all(
        counts[k] == 0
        for k in (
            "canonical_players_deleted",
            "alias_rows_deleted",
            "historical_gsis_transfers",
            "raw_records_modified",
        )
    )
    assert validate_plan(plan, report) == plan
    assert validate_plan(plan) == plan
    assert not any(plan["safety"].values())


def test_split_preserves_legacy_alias_and_exact_espn_identity(tmp_path):
    plan = build_plan(integrated_report(tmp_path, "split"))
    candidate = plan["candidates"][0]
    before = candidate["expected_before"]
    operations = candidate["proposed_operations"]
    assert operations[2]["expected_alias"] == next(
        a for a in before["aliases"] if a["namespace"] == "espn"
    )
    legacy = next(a for a in before["aliases"] if a["namespace"] == "gsis")
    assert legacy["external_id"] == "legacy"
    after = candidate["expected_after"]
    stored = next(
        a for a in after["aliases"] if a.get("player_external_id") == legacy["player_external_id"]
    )
    assert stored["owner"] == {"kind": "existing_player", "player_id": legacy["player_id"]}
    assert stored["created_at"] == legacy["created_at"]
    new_alias = next(a for a in after["aliases"] if "player_external_id" not in a)
    assert set(new_alias) == {"namespace", "external_id", "owner"}
    assert after["new_players"] == [
        {"kind": "new_player", "logical_ref": "new_player:gsis:" + candidate["pending_gsis_id"]}
    ]


@pytest.mark.parametrize("scenario,mutating,blocked", [("independent", 2, 0), ("mixed", 1, 1)])
def test_multi_candidate_batch_semantics(tmp_path, scenario, mutating, blocked):
    report = integrated_report(tmp_path, scenario)
    plan = build_plan(report)
    validate_plan(plan, report)
    assert plan["counts"]["proposed_mutating_candidates"] == mutating
    assert plan["counts"]["blocked_candidates"] == blocked
    assert plan["expected_mutation_counts"]["gsis_links_inserted"] == mutating
    assert plan["batch_status"]["complete_mutation_batch_eligible"] is (not bool(blocked))
    assert not plan["batch_status"]["operationally_authorized"]


def test_multiple_appearances_and_explicit_subset_preserve_scope_counts(tmp_path):
    report = integrated_report(tmp_path, "independent", appearances=3, subset=True)
    plan = build_plan(report)
    validate_plan(plan)
    assert len(plan["candidates"]) == 1
    assert plan["candidates"][0]["affected_rows"] == 3
    assert len(plan["candidates"][0]["source_appearance_refs"]) == 3
    assert plan["counts"]["scope_unresolved_source_rows"] == 4
    assert plan["counts"]["source_appearances_affected"] == 3


def test_shared_owner_blocks_all_implicated_proposals(tmp_path):
    report = integrated_report(tmp_path, "shared")
    assert all(c["disposition"] == "BLOCK" for c in report["candidates"])
    # An attacker can rehash an invented positive disposition; it still cannot
    # escape the accepted resolver or choose one shared-owner proposal as winner.
    for candidate in report["candidates"]:
        candidate.update(
            disposition="POTENTIAL_ATTACH_VERIFIED_GSIS",
            state="verified_attachment_candidate",
            blocking_reason_codes=[],
            evidence_status="SUPPORTED",
            dependency_status="CHECKED",
        )
    report["counts"]["blocked_candidates"] = 0
    rehash(report)
    plan = build_plan(report)
    assert all(c["action"] == "BLOCK" for c in plan["candidates"])
    assert all(
        "PLANNER_CROSS_CANDIDATE_CONFLICT" in c["planner_blockers"] for c in plan["candidates"]
    )
    assert all(not c["proposed_operations"] for c in plan["candidates"])
    validate_plan(plan)


def test_incidental_clocks_and_object_key_order_do_not_change_plan(tmp_path):
    report = integrated_report(tmp_path, "split")
    first = build_plan(report, created_at="2026-12-03T00:00:00+00:00")
    report["created_at"] = "2026-12-03T01:00:00+00:00"
    second = build_plan(
        dict(reversed(list(report.items()))), created_at="2026-12-03T02:00:00+00:00"
    )
    assert first["plan_fingerprint"] == second["plan_fingerprint"]
    assert {k: v for k, v in first.items() if k != "created_at"} == {
        k: v for k, v in second.items() if k != "created_at"
    }


@pytest.mark.parametrize("field", ["source_snapshot_fingerprint", "external_evidence_fingerprint"])
def test_inherited_fingerprints_are_bound_without_false_reverification(tmp_path, field):
    report = integrated_report(tmp_path)
    first = build_plan(report)
    report[field] = "f" * 64
    rehash(report)
    second = build_plan(report)
    assert first["plan_fingerprint"] != second["plan_fingerprint"]
    assert field in second["integrity_verification"]["inherited_fingerprints"]
    assert not second["integrity_verification"]["original_evidence_bytes_reverified"]


@pytest.mark.parametrize(
    "failure", ["missing_claim", "missing_resolution", "reused_record", "functional", "unknown"]
)
def test_insufficient_positive_discovery_is_downgraded(tmp_path, failure):
    report = integrated_report(tmp_path, "split")
    if failure in {"missing_claim", "missing_resolution", "reused_record"}:
        claims = report["evidence_inventory"]["external"]["claims"]
        if failure == "reused_record":
            claim = next(c for c in claims if c["claim_type"] == "ESPN_OWNERSHIP")
            claim["evidence_refs"] = next(
                c["evidence_refs"] for c in claims if c["claim_type"] == "DISTINCT_PERSONS"
            )
        else:
            kind = (
                "CONTRADICTION_RESOLUTION" if failure == "missing_resolution" else "ESPN_OWNERSHIP"
            )
            claims[:] = [c for c in claims if c["claim_type"] != kind]
        report["candidates"][0]["external_evidence_refs"] = sorted(
            {r for c in claims for r in c["evidence_refs"]}
        )
    elif failure == "functional":
        dep = next(
            d
            for d in report["coverage"]["verified_relational_dependencies"]
            if d["referencing_table"] == "player_game_availability"
        )
        dep["counts"][0]["matching_rows"] = 1
    else:
        report["coverage"]["unresolved_dependency_surfaces"].append("synthetic:unknown")
    rehash(report, dependency=failure in {"functional", "unknown"})
    plan = build_plan(report)
    assert plan["candidates"][0]["action"] == "BLOCK"
    assert plan["candidates"][0]["planner_blockers"]
    assert not any(plan["expected_mutation_counts"].values())
    validate_plan(plan)


def test_original_block_is_never_upgraded(tmp_path):
    report = integrated_report(tmp_path, "mixed")
    plan = build_plan(report)
    originals = {c["pending_gsis_id"]: c for c in report["candidates"]}
    for candidate in plan["candidates"]:
        if originals[candidate["pending_gsis_id"]]["disposition"] == "BLOCK":
            assert candidate["action"] == "BLOCK" and candidate["expected_after"] is None
            assert not candidate["proposed_operations"]
        else:
            assert candidate["action"] in MUTATING


def test_independent_splits_have_distinct_symbolic_destinations(tmp_path):
    report = integrated_report(tmp_path, "two_splits")
    plan = build_plan(report)
    validate_plan(plan, report)
    assert plan["counts"]["actions"]["SPLIT_MISLINKED_IDENTITY"] == 2
    assert plan["expected_mutation_counts"]["canonical_players_created"] == 2
    assert (
        len({c["expected_after"]["new_players"][0]["logical_ref"] for c in plan["candidates"]}) == 2
    )


@pytest.mark.parametrize(
    "field", ["alias_clock", "source_clock", "retrieval_clock", "dependency_review"]
)
def test_semantic_clocks_and_dependency_changes_change_plan_fingerprint(tmp_path, field):
    report = integrated_report(tmp_path)
    first = build_plan(report)
    if field == "alias_clock":
        report["evidence_inventory"]["aliases"][0]["created_at"] = "2026-01-01T00:00:00+00:00"
    elif field == "source_clock":
        report["candidates"][0]["source_appearance_refs"][0]["observed_at"] = (
            "2026-01-01T00:00:00+00:00"
        )
    elif field == "retrieval_clock":
        report["evidence_inventory"]["external"]["artifacts"][0]["retrieved_at_utc"] = (
            "2026-01-01T00:00:00+00:00"
        )
    else:
        for review in (
            report["coverage"]["reviewed_non_relational_surfaces"],
            report["evidence_inventory"]["external"]["dependency_review"],
        ):
            review[0]["review_reference"] = "changed review"
    rehash(report, identity=True, dependency=True)
    second = build_plan(report)
    validate_plan(second)
    assert first["plan_fingerprint"] != second["plan_fingerprint"]


def test_unknown_raw_coverage_is_valid_blocked_data_not_zero_dependencies(tmp_path, monkeypatch):
    from nfl_quant.core.players.remediation import pbp_references

    monkeypatch.setattr(pbp_references, "MAX_RAW_VERSIONS", 0)
    report = integrated_report(tmp_path)
    plan = build_plan(report)
    validate_plan(plan, report)
    assert plan["candidates"][0]["action"] == "BLOCK"
    assert not any(plan["expected_mutation_counts"].values())
    pbp = next(
        s
        for s in plan["discovery_binding"]["coverage"]["raw_identifier_surfaces"]
        if "contract_version" in s
    )
    assert pbp["coverage_status"] == "UNKNOWN" and pbp["matching_rows"] is None


def test_identical_full_record_fingerprints_cannot_support_a_split(tmp_path):
    from nfl_quant.core.players.remediation import discover

    from .conftest import A, alias
    from .coverage_fixtures import CoverageEngine
    from .test_evidence_semantics import correction, split_fixture

    row = dict(correction(), gsis_id=A)
    path, _ = split_fixture(tmp_path, [row, dict(row)], indexes=(0, 1, 1))
    engine = CoverageEngine()
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [alias("espn", "123"), alias("gsis", "legacy", index=2)]
    report = discover(
        engine,
        source_id=1,
        selections=[dict(season=2024, ingestion_run_id=53)],
        candidate_ids=[A],
        evidence_manifest=path,
    )
    candidate = report["candidates"][0]
    candidate.update(
        disposition="POTENTIAL_SPLIT_MISLINKED_IDENTITY",
        state="verified_split_candidate",
        blocking_reason_codes=[],
        evidence_status="SUPPORTED",
        dependency_status="CHECKED",
    )
    report["counts"]["blocked_candidates"] = 0
    rehash(report)
    plan = build_plan(report)
    assert plan["candidates"][0]["action"] == "BLOCK"
    assert "PLANNER_DISCOVERY_POSITIVE_UNSUPPORTED" in plan["candidates"][0]["planner_blockers"]
