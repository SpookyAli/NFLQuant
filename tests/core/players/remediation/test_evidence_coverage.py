"""Large complete scans, separate retention budgets, and residual assertion semantics."""

import json
from hashlib import sha256

import pytest

from nfl_quant.core.players.remediation import discovery as discovery_module
from nfl_quant.core.players.remediation import evidence as module
from nfl_quant.core.players.remediation.contracts import DiscoveryError, digest

from .conftest import A, B, alias, make_manifest, save
from .coverage_fixtures import CoverageEngine
from .test_evidence_semantics import (
    correction,
    pair_classification,
    split_classification,
    split_fixture,
)
from .test_integrated_coverage import attachment, run


def collection(tmp_path, rows, index=0):
    path, manifest = make_manifest(tmp_path, records=rows)
    manifest["claims"][0]["evidence_refs"][0].update(
        record_locator=f"/{index}",
        selected_fields=rows[index],
        record_fingerprint=digest(rows[index]),
    )
    save(path, manifest)
    return path, manifest


def test_complete_25000_record_scan_late_reverse_match_and_compact_report(tmp_path):
    rows = [dict(gsis_id=f"00-{i + 100:07d}", espn_id=str(i + 10000)) for i in range(25000)]
    rows[15000], rows[-1] = dict(gsis_id=A, espn_id="123"), dict(gsis_id=B, espn_id="123")
    path, _ = collection(tmp_path, rows, 15000)
    engine = CoverageEngine()
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [alias("espn", "123")]
    first, second = run(engine, path), run(engine, path)
    assert first["discovery_fingerprint"] == second["discovery_fingerprint"]
    scope = first["coverage"]["external_investigation"]
    assert scope == dict(
        records_scanned=25000, matching_records=2, retained_records=2, diagnostics=[], limits=[]
    )
    assert first["coverage"]["external_artifacts"][0]["coverage_status"] == "COMPLETE"
    assert first["candidates"][0]["disposition"] == "BLOCK"
    assert "EVIDENCE_CONTRADICTION" in first["candidates"][0]["blocking_reason_codes"]
    assert len(json.dumps(first)) < 60000
    rows[-1]["espn_id"] = "987654321"
    path, _ = collection(tmp_path, rows, 15000)
    third = run(engine, path)
    assert third["discovery_fingerprint"] != first["discovery_fingerprint"]
    assert third["candidates"][0]["disposition"] == "POTENTIAL_ATTACH_VERIFIED_GSIS"


@pytest.mark.parametrize(
    "limit",
    [
        "MAX_RECORDS_SCANNED",
        "MAX_RELEVANT_RECORDS_RETAINED",
        "MAX_CONNECTED_IDENTIFIERS",
        "MAX_CLOSURE_ITERATIONS",
    ],
)
def test_resource_budgets_fail_closed(tmp_path, monkeypatch, limit):
    path, _ = collection(tmp_path, [dict(gsis_id=A, espn_id="123"), dict(gsis_id=B, espn_id="123")])
    monkeypatch.setattr(module, limit, 1)
    loaded = module.load_evidence(path)
    found, _ = module.relevant_identity_records(loaded, dict(gsis={A}, espn={"123"}))
    assert (
        any(r["coverage_status"] != "COMPLETE" for r in loaded["coverage"])
        or loaded["investigation_diagnostics"]
    )
    assert len(found) <= 2
    assert pair_classification(path)["disposition"] == "BLOCK"


@pytest.mark.parametrize("container", ["same", "reserialized"])
def test_duplicate_complete_content_cannot_support_independence(tmp_path, container):
    row = dict(correction(), gsis_id=A)
    path, manifest = split_fixture(tmp_path, [row, dict(row)], indexes=(0, 1, 1))
    if container == "reserialized":
        data = json.dumps([row], indent=4).encode()
        (tmp_path / "other.json").write_bytes(data)
        artifact = dict(
            manifest["artifacts"][0],
            artifact_id="other",
            relative_path="other.json",
            sha256=sha256(data).hexdigest(),
        )
        manifest["artifacts"].append(artifact)
        for claim in manifest["claims"][1:]:
            claim["evidence_refs"][0].update(artifact_id="other", record_locator="/0")
        save(path, manifest)
    assert split_classification(path)["disposition"] == "BLOCK"


@pytest.mark.parametrize(
    "field,value",
    [
        ("distinct_persons", False),
        ("supersedes_historical_pair", False),
        ("investigation_complete", False),
        ("no_additional_identity_conflict_found", False),
        ("distinct_persons", None),
        ("distinct_persons", "false"),
        ("distinct_persons", 0),
    ],
)
def test_relevant_negative_and_unconfirmed_assertions_block(tmp_path, field, value):
    negative = (
        correction(**{field: value})
        if field in {"distinct_persons", "supersedes_historical_pair"}
        else dict(
            gsis_id=A, investigation_complete=True, no_additional_identity_conflict_found=True
        )
    )
    negative[field] = value
    path, _ = split_fixture(tmp_path, [dict(gsis_id=A, espn_id="123"), correction(), negative])
    result = split_classification(path)
    assert result["disposition"] == "BLOCK"
    assert set(result["blocking_reason_codes"]) & {
        "EVIDENCE_CONTRADICTION",
        "EVIDENCE_SCOPE_INCOMPLETE",
    }


def test_reviewed_correction_must_explicitly_resolve_exact_negative_record(tmp_path):
    negative = correction(distinct_persons=False)
    positive = correction(resolves_record_fingerprints=[digest(negative)])
    path, manifest = split_fixture(tmp_path, [dict(gsis_id=A, espn_id="123"), positive, negative])
    assert split_classification(path)["disposition"] == "POTENTIAL_SPLIT_MISLINKED_IDENTITY"
    manifest["claims"][2]["review_status"] = "incomplete"
    save(path, manifest)
    assert split_classification(path)["disposition"] == "BLOCK"


def test_csv_boolean_text_is_not_an_authoritative_assertion(tmp_path):
    path, manifest = make_manifest(tmp_path)
    row = dict(gsis_id=A, espn_id="123", investigation_complete="false")
    data = f"gsis_id,espn_id,investigation_complete\n{A},123,false\n".encode()
    (tmp_path / "evidence.dat").write_bytes(data)
    manifest["artifacts"][0].update(media_type="text/csv", sha256=sha256(data).hexdigest())
    manifest["claims"][0]["evidence_refs"][0].update(
        record_locator=1, selected_fields=row, record_fingerprint=digest(row)
    )
    save(path, manifest)
    loaded = module.load_evidence(path)
    assert (
        next(iter(loaded["identity_records"].values()))["identity_projection"]["assertion_states"][
            "investigation_complete"
        ]
        == "MALFORMED"
    )
    assert pair_classification(path)["disposition"] == "BLOCK"


def test_report_evidence_budget_is_separate_and_fails_closed(tmp_path, monkeypatch):
    engine, path = attachment(tmp_path)
    monkeypatch.setattr(discovery_module, "MAX_REPORT_EVIDENCE_RECORDS", 0)
    with pytest.raises(DiscoveryError, match="EVIDENCE_SCOPE_INCOMPLETE"):
        run(engine, path)


@pytest.mark.parametrize("field", ["distinct_persons", "supersedes_historical_pair"])
def test_correction_assertions_without_person_roles_are_unconfirmed(tmp_path, field):
    path, _ = make_manifest(tmp_path, records=[dict(gsis_id=A, espn_id="123", **{field: False})])
    result = pair_classification(path)
    assert result["disposition"] == "BLOCK"
    assert "EVIDENCE_SCOPE_INCOMPLETE" in result["blocking_reason_codes"]


@pytest.mark.parametrize("kind", ["pair", "correction", "distinct", "resolved"])
def test_incomplete_investigation_cannot_be_waived_by_positive_claims(tmp_path, kind):
    negative = (
        dict(gsis_id=A, espn_id="123", investigation_complete=False)
        if kind == "pair"
        else correction(investigation_complete=False)
    )
    if kind == "distinct":
        del negative["corrected_gsis_id"]
        del negative["supersedes_historical_pair"]
    positive = correction(investigation_complete=True)
    if kind == "resolved":
        positive["resolves_record_fingerprints"] = [digest(negative)]
    # All positive claims cite rows 0/1; the relevant negative row is uncited.
    path, _ = split_fixture(tmp_path, [dict(gsis_id=A, espn_id="123"), positive, negative])
    result = split_classification(path)
    assert result["disposition"] == "BLOCK"
    assert "EVIDENCE_SCOPE_INCOMPLETE" in result["blocking_reason_codes"]


@pytest.mark.parametrize(
    "value,state,blocked",
    [
        (None, "NULL", True),
        (False, "FALSE", True),
        (True, "TRUE", False),
        ("false", "MALFORMED", True),
    ],
)
def test_directional_investigation_assertion_states(tmp_path, value, state, blocked):
    row = correction(investigation_complete=value)
    path, _ = split_fixture(tmp_path, [dict(gsis_id=A, espn_id="123"), row])
    loaded = module.load_evidence(path)
    projection = next(
        r["identity_projection"]
        for r in loaded["identity_records"].values()
        if r["identity_projection"]["record_type"] == "CORRECTION"
    )
    assert projection["assertion_states"]["investigation_complete"] == state
    result = split_classification(path)
    assert (result["disposition"] == "BLOCK") is blocked


@pytest.mark.parametrize("resolved", [False, True])
def test_directional_negative_conflict_requires_exact_resolution(tmp_path, resolved):
    negative = correction(no_additional_identity_conflict_found=False)
    positive = correction()
    if resolved:
        positive["resolves_record_fingerprints"] = [digest(negative)]
    path, _ = split_fixture(tmp_path, [dict(gsis_id=A, espn_id="123"), positive, negative])
    result = split_classification(path)
    assert (result["disposition"] == "POTENTIAL_SPLIT_MISLINKED_IDENTITY") is resolved
    assert ("EVIDENCE_CONTRADICTION" in result["blocking_reason_codes"]) is not resolved


def test_unrelated_directional_negative_does_not_block_candidate(tmp_path):
    unrelated = correction(
        historical_gsis_id="other",
        pending_gsis_id=B,
        corrected_gsis_id=B,
        espn_id="456",
        investigation_complete=False,
        no_additional_identity_conflict_found=False,
    )
    path, _ = split_fixture(tmp_path, [dict(gsis_id=A, espn_id="123"), correction(), unrelated])
    assert split_classification(path)["disposition"] == "POTENTIAL_SPLIT_MISLINKED_IDENTITY"
