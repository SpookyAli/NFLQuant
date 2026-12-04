"""CRD-F015: immutable physical locations cannot provide conflicting evidence."""

from copy import deepcopy

import pytest

from nfl_quant.core.players.remediation import discover
from nfl_quant.core.players.remediation.contracts import digest
from nfl_quant.core.players.remediation.discovery_validation import validate_discovery
from nfl_quant.core.players.remediation.evidence import identity_projection, record_identity
from nfl_quant.core.players.remediation.plan_contract import (
    PlanValidationError,
    semantic_fingerprint,
)
from nfl_quant.core.players.remediation.plan_validation import validate_plan
from nfl_quant.core.players.remediation.planner import build_plan

from .conftest import A, alias, make_manifest, save
from .coverage_fixtures import CoverageEngine
from .planner_fixtures import integrated_report, rehash
from .test_evidence_semantics import correction, split_fixture


def _discover(path):
    engine = CoverageEngine()
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [alias("espn", "123"), alias("gsis", "legacy", index=2)]
    return discover(
        engine,
        source_id=1,
        selections=[dict(season=2024, ingestion_run_id=53)],
        candidate_ids=[A],
        evidence_manifest=path,
    )


def _identity_key(report, record):
    artifact = next(
        a
        for a in report["evidence_inventory"]["external"]["artifacts"]
        if a["sha256"] == record["artifact_sha256"]
    )
    return record_identity(
        record["artifact_sha256"],
        record["record_locator"],
        record["record_fingerprint"],
        artifact["media_type"],
    )


def _relocate(report, key, locator):
    inventory = report["evidence_inventory"]
    record = inventory["identity_records"].pop(key)
    record["record_locator"] = locator
    new_key = _identity_key(report, record)
    inventory["identity_records"][new_key] = record
    remapped = {}
    for old_ref, entry in list(inventory["records"].items()):
        if entry["record_identity"] != key:
            continue
        del inventory["records"][old_ref]
        entry["record_identity"] = new_key
        entry["reference"]["record_locator"] = locator
        replacement = digest(entry["reference"])
        inventory["records"][replacement] = entry
        remapped[old_ref] = replacement
    for claim in inventory["external"]["claims"]:
        claim["evidence_refs"] = [remapped.get(k, k) for k in claim["evidence_refs"]]
    for candidate in report["candidates"]:
        candidate["external_evidence_refs"] = sorted(
            remapped.get(k, k) for k in candidate["external_evidence_refs"]
        )
        candidate["external_identity_record_refs"] = sorted(
            new_key if k == key else k for k in candidate["external_identity_record_refs"]
        )
    return rehash(report)


@pytest.mark.parametrize("media", ["application/json", "text/csv"])
def test_conflicting_fingerprints_at_one_physical_location_are_rejected(tmp_path, media):
    path, _ = make_manifest(tmp_path, media=media)
    report = _discover(path)
    inventory = report["evidence_inventory"]
    original = next(iter(inventory["identity_records"].values()))
    forged = dict(deepcopy(original), record_fingerprint="f" * 64)
    new_identity = _identity_key(report, forged)
    inventory["identity_records"][new_identity] = forged
    entry = deepcopy(next(iter(inventory["records"].values())))
    entry["reference"]["record_fingerprint"] = forged["record_fingerprint"]
    entry["record_identity"] = new_identity
    reference_key = digest(entry["reference"])
    inventory["records"][reference_key] = entry
    inventory["external"]["claims"][0]["evidence_refs"].append(reference_key)
    rehash(report)
    assert all(k == digest(r["reference"]) for k, r in inventory["records"].items())
    assert all(k == _identity_key(report, r) for k, r in inventory["identity_records"].items())
    with pytest.raises(PlanValidationError, match="PHYSICAL_EVIDENCE_CONFLICT"):
        validate_discovery(report)


def test_rehashed_split_cannot_use_two_representations_of_one_physical_record(tmp_path):
    report = integrated_report(tmp_path, "split")
    plan = build_plan(report)
    records = report["evidence_inventory"]["identity_records"]
    ownership = next(
        r for r in records.values() if r["identity_projection"]["record_type"] == "IDENTIFIER_PAIR"
    )
    distinct = next(
        k for k, r in records.items() if r["identity_projection"]["record_type"] == "CORRECTION"
    )
    _relocate(report, distinct, ownership["record_locator"])
    with pytest.raises(PlanValidationError, match="PHYSICAL_EVIDENCE_CONFLICT"):
        build_plan(report)
    plan["discovery_binding"] = {k: v for k, v in report.items() if k != "created_at"}
    plan["discovery_fingerprint"] = report["discovery_fingerprint"]
    plan["plan_fingerprint"] = semantic_fingerprint(plan, "plan_fingerprint")
    with pytest.raises(PlanValidationError, match="PHYSICAL_EVIDENCE_CONFLICT"):
        validate_plan(plan)


def test_conflicting_retained_projection_at_one_physical_record_is_rejected(tmp_path):
    report = integrated_report(tmp_path)
    records = report["evidence_inventory"]["identity_records"]
    forged = deepcopy(next(iter(records.values())))
    forged["record_fingerprint"] = "f" * 64
    forged["identity_projection"] = identity_projection(dict(gsis_id=A, espn_id="456"))
    records[_identity_key(report, forged)] = forged
    rehash(report)
    with pytest.raises(PlanValidationError, match="PHYSICAL_EVIDENCE_CONFLICT"):
        validate_discovery(report)


def test_record_reuse_across_claims_and_artifact_ids_is_not_false_independence(tmp_path):
    path, manifest = split_fixture(tmp_path)
    artifact = dict(manifest["artifacts"][0], artifact_id="same-bytes")
    manifest["artifacts"].append(artifact)
    manifest["claims"][2]["evidence_refs"][0]["artifact_id"] = "same-bytes"
    save(path, manifest)
    report = _discover(path)
    plan = build_plan(report)
    assert plan["candidates"][0]["action"] == "SPLIT_MISLINKED_IDENTITY"
    assert len(report["evidence_inventory"]["identity_records"]) == 2
    assert (
        len({r["record_identity"] for r in report["evidence_inventory"]["records"].values()}) == 2
    )
    validate_plan(plan, report)


@pytest.mark.parametrize("copied_artifact", [False, True])
def test_identical_content_never_provides_independent_split_support(tmp_path, copied_artifact):
    row = dict(correction(), gsis_id=A)
    path, manifest = split_fixture(
        tmp_path,
        [row, dict(row)] if not copied_artifact else [row],
        indexes=(0, 1, 1) if not copied_artifact else (0, 0, 0),
    )
    if copied_artifact:
        manifest["artifacts"].append(dict(manifest["artifacts"][0], artifact_id="copy"))
        manifest["claims"][1]["evidence_refs"][0]["artifact_id"] = "copy"
        save(path, manifest)
    report = _discover(path)
    plan = build_plan(report)
    assert plan["candidates"][0]["action"] == "BLOCK"
    assert (
        len(
            {
                r["record_fingerprint"]
                for r in report["evidence_inventory"]["identity_records"].values()
            }
        )
        == 1
    )
    validate_plan(plan)


@pytest.mark.parametrize(
    "field,value",
    [
        ("source_record_hash", "f" * 64),
        ("gsis_id", "00-9999999"),
        ("espn_id", "456"),
        ("ingestion_run_id", 999),
        ("source_partition_season", 2025),
        ("observed_at", "2026-01-01T00:00:00+00:00"),
        ("run_finished_at", "2026-01-01T00:00:00+00:00"),
    ],
)
def test_conflicting_physical_depth_chart_records_are_rejected(tmp_path, field, value):
    report = integrated_report(tmp_path, "depth")
    records = report["evidence_inventory"]["crosswalk"]
    forged = dict(next(iter(records.values())), **{field: value})
    records[digest(forged)] = forged
    rehash(report)
    with pytest.raises(PlanValidationError, match="PHYSICAL_CROSSWALK_CONFLICT"):
        validate_discovery(report)


def test_equal_depth_chart_numeric_ids_in_different_eras_are_distinct(tmp_path):
    report = integrated_report(tmp_path, "depth")
    records = report["evidence_inventory"]["crosswalk"]
    snapshot = dict(next(iter(records.values())), era="snapshot")
    records[digest(snapshot)] = snapshot
    report["candidates"][0]["crosswalk_evidence"] = sorted(records)
    rehash(report)
    plan = build_plan(report)
    assert plan["candidates"][0]["action"] == "ATTACH_VERIFIED_GSIS"
    validate_plan(plan, report)
