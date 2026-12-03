"""PR #46 evidence direction, underlying-record separation and collection coverage."""

import json
from hashlib import sha256

import pytest

from nfl_quant.core.players.remediation import discover
from nfl_quant.core.players.remediation import evidence as module
from nfl_quant.core.players.remediation.classification import classify
from nfl_quant.core.players.remediation.contracts import digest

from .conftest import A, B, ReadEngine, alias, make_manifest, save


def correction(**updates):
    return dict(
        dict(
            historical_gsis_id="legacy",
            pending_gsis_id=A,
            corrected_gsis_id=A,
            espn_id="123",
            distinct_persons=True,
            supersedes_historical_pair=True,
        ),
        **updates,
    )


def split_fixture(tmp_path, records=None, indexes=(0, 1, 1), projections=None):
    records = [dict(gsis_id=A, espn_id="123"), correction()] if records is None else records
    path, manifest = make_manifest(
        tmp_path, records=records, category="E5", claim_type="ESPN_OWNERSHIP"
    )
    base = manifest["claims"][0]
    claims = []
    for n, (kind, index) in enumerate(
        zip(
            ("ESPN_OWNERSHIP", "DISTINCT_PERSONS", "CONTRADICTION_RESOLUTION"), indexes, strict=True
        )
    ):
        ref = dict(
            artifact_id="fixture",
            record_locator=f"/{index}",
            selected_fields=records[index] if projections is None else projections[n],
            record_fingerprint=digest(records[index]),
        )
        claims.append(
            dict(
                base,
                claim_id=kind,
                claim_type=kind,
                evidence_refs=[ref],
                applicable_identifiers=dict(gsis=[A] if n == 0 else [A, "legacy"], espn=["123"]),
            )
        )
    manifest["claims"] = claims
    save(path, manifest)
    return path, manifest


def split_classification(path):
    return classify(
        A,
        dict(
            aliases=[alias("espn", "123"), alias("gsis", "legacy", index=2)],
            identifiers=dict(gsis=[A, "legacy"], espn=["123"]),
            records=[],
        ),
        module.load_evidence(path),
        dict(unresolved_dependency_surfaces=[], verified_relational_dependencies=[]),
    )


def assert_blocked(path):
    result = split_classification(path)
    assert result["disposition"] == "BLOCK" and result["blocking_reason_codes"]
    return result


def test_valid_direction_and_separate_record_locators(tmp_path):
    path, _ = split_fixture(tmp_path)
    evidence = module.load_evidence(path)
    refs = list(evidence["records"].values())
    assert refs[0]["record_identity"] != refs[1]["record_identity"]
    assert len({r["artifact_sha256"] for r in evidence["identity_records"].values()}) == 1
    assert split_classification(path)["disposition"] == "POTENTIAL_SPLIT_MISLINKED_IDENTITY"


@pytest.mark.parametrize(
    "change",
    [
        "inverted",
        "corrected_historical",
        "espn",
        "candidate",
        "contradictory_records",
        "mixed_claim_direction",
    ],
)
def test_incompatible_split_directions_block(tmp_path, change):
    records = [dict(gsis_id=A, espn_id="123"), correction()]
    indexes = (0, 1, 1)
    if change == "inverted":
        records[1] = correction(
            historical_gsis_id=A, pending_gsis_id="legacy", corrected_gsis_id="legacy"
        )
    elif change == "corrected_historical":
        records[1]["corrected_gsis_id"] = "legacy"
    elif change == "espn":
        records[1]["espn_id"] = "456"
    elif change == "candidate":
        records[1] = correction(pending_gsis_id=B, corrected_gsis_id=B)
    else:
        records.append(
            correction(historical_gsis_id=A, pending_gsis_id="legacy", corrected_gsis_id="legacy")
        )
        if change == "mixed_claim_direction":
            indexes = (0, 2, 1)
    path, _ = split_fixture(tmp_path, records, indexes)
    assert "EVIDENCE_CONTRADICTION" in assert_blocked(path)["blocking_reason_codes"]


@pytest.mark.parametrize("duplicate", ["projections", "claim_ids", "artifact_ids", "copied_path"])
def test_same_record_never_establishes_separate_support(tmp_path, duplicate):
    row = dict(correction(), gsis_id=A)
    projections = [
        dict(gsis_id=A, espn_id="123"),
        dict(historical_gsis_id="legacy", pending_gsis_id=A, distinct_persons=True),
        row,
    ]
    path, manifest = split_fixture(tmp_path, [row], (0, 0, 0), projections)
    if duplicate in {"artifact_ids", "copied_path"}:
        artifact = dict(manifest["artifacts"][0], artifact_id="identical-copy")
        if duplicate == "copied_path":
            artifact["relative_path"] = "copy.dat"
            (tmp_path / "copy.dat").write_bytes((tmp_path / "evidence.dat").read_bytes())
        manifest["artifacts"].append(artifact)
        manifest["claims"][1]["evidence_refs"][0]["artifact_id"] = artifact["artifact_id"]
    if duplicate == "claim_ids":
        manifest["claims"].append(dict(manifest["claims"][1], claim_id="same-record-again"))
    save(path, manifest)
    evidence = module.load_evidence(path)
    assert len({r["record_identity"] for r in evidence["records"].values()}) == 1
    assert len(evidence["identity_records"]) == 1
    assert_blocked(path)


def test_unresolved_provider_independence_is_not_proven_by_record_separation(tmp_path):
    path, manifest = split_fixture(tmp_path)
    manifest["claims"][0]["limitations"] = ["Provider factual independence remains unresolved"]
    save(path, manifest)
    assert_blocked(path)


def pair_classification(path):
    return classify(
        A,
        dict(aliases=[alias("espn", "123")], records=[], identifiers=dict(gsis=[A], espn=["123"])),
        module.load_evidence(path),
        dict(unresolved_dependency_surfaces=[], verified_relational_dependencies=[]),
    )


@pytest.mark.parametrize("media", ["application/json", "text/csv"])
def test_uncited_reverse_pair_in_same_artifact_blocks(tmp_path, media):
    path, manifest = make_manifest(
        tmp_path, records=[dict(gsis_id=A, espn_id="123"), dict(gsis_id=B, espn_id="123")]
    )
    if media == "text/csv":
        data = f"gsis_id,espn_id\n{A},123\n{B},123\n".encode()
        (tmp_path / "evidence.dat").write_bytes(data)
        manifest["artifacts"][0].update(media_type=media, sha256=sha256(data).hexdigest())
        manifest["claims"][0]["evidence_refs"][0]["record_locator"] = 1
    # The reviewed projection deliberately omits an identity-bearing field.
    manifest["claims"][0]["evidence_refs"][0]["selected_fields"] = dict(gsis_id=A)
    save(path, manifest)
    assert "EVIDENCE_CONTRADICTION" in pair_classification(path)["blocking_reason_codes"]
    engine = ReadEngine()
    engine.inputs["players"] = [7, 8]
    engine.inputs["mappings"] = [alias("espn", "123"), alias("gsis", B, 8, 2)]
    report = discover(
        engine,
        source_id=1,
        selections=[dict(season=2024, ingestion_run_id=53)],
        candidate_ids=[A],
        evidence_manifest=path,
    )
    assert B in report["candidates"][0]["investigated_identifiers"]["gsis"]
    assert len(report["evidence_inventory"]["identity_records"]) == 2
    assert "raw.nflverse_pbp.raw_payload" in report["coverage"]["unresolved_dependency_surfaces"]


def test_omitted_correction_fields_cannot_hide_opposite_direction(tmp_path):
    wrong = correction(historical_gsis_id=A, pending_gsis_id="legacy", corrected_gsis_id="legacy")
    path, _ = split_fixture(
        tmp_path,
        [dict(gsis_id=A, espn_id="123"), wrong],
        projections=[dict(gsis_id=A), dict(distinct_persons=True), dict(espn_id="123")],
    )
    assert "EVIDENCE_CONTRADICTION" in assert_blocked(path)["blocking_reason_codes"]


def test_incompatible_correction_cannot_be_bypassed_through_attachment_branch(tmp_path):
    path, _ = make_manifest(
        tmp_path,
        records=[
            dict(gsis_id=A, espn_id="123"),
            correction(historical_gsis_id=A, pending_gsis_id=B, corrected_gsis_id=B),
        ],
    )
    result = pair_classification(path)
    assert result["disposition"] == "BLOCK"
    assert "EVIDENCE_CONTRADICTION" in result["blocking_reason_codes"]


@pytest.mark.parametrize("value,state", [(None, "NULL"), ("", "EMPTY")])
def test_optional_identifiers_are_explicit_and_do_not_create_nodes(tmp_path, value, state):
    row = dict(
        gsis_id=A,
        espn_id="123",
        historical_gsis_id=value,
        pending_gsis_id=value,
        corrected_gsis_id=value,
    )
    path, _ = make_manifest(tmp_path, records=[row])
    loaded = module.load_evidence(path)
    record = next(iter(loaded["identity_records"].values()))
    assert record["identity_projection"]["identifier_states"]["historical_gsis_id"] == state
    assert module.record_identifiers(record) == dict(gsis={A}, espn={"123"})
    assert loaded["coverage"][0]["coverage_status"] == "COMPLETE"


def test_empty_csv_cells_are_not_graph_nodes(tmp_path):
    path, manifest = make_manifest(tmp_path, media="text/csv")
    data = f"gsis_id,espn_id\n{A},123\n,\n".encode()
    (tmp_path / "evidence.dat").write_bytes(data)
    manifest["artifacts"][0]["sha256"] = sha256(data).hexdigest()
    save(path, manifest)
    records, ids = module.relevant_identity_records(
        module.load_evidence(path), dict(gsis={A}, espn=set())
    )
    assert len(records) == 1 and ids == dict(gsis={A}, espn={"123"})


def test_nested_collection_is_explicitly_incomplete(tmp_path):
    path, manifest = make_manifest(tmp_path)
    data = json.dumps(dict(records=[dict(gsis_id=A, espn_id="123")])).encode()
    (tmp_path / "evidence.dat").write_bytes(data)
    manifest["artifacts"][0]["sha256"] = sha256(data).hexdigest()
    manifest["claims"][0]["evidence_refs"][0]["record_locator"] = "/records/0"
    save(path, manifest)
    assert "EVIDENCE_SCOPE_INCOMPLETE" in pair_classification(path)["blocking_reason_codes"]


def test_identity_header_does_not_make_nested_collection_supported(tmp_path):
    path, _ = make_manifest(
        tmp_path, records=[dict(gsis_id=A, espn_id="123", records=[dict(gsis_id=B, espn_id="123")])]
    )
    loaded = module.load_evidence(path)
    assert loaded["coverage"][0]["coverage_status"] == "INCOMPLETE"
    assert "EVIDENCE_SCOPE_INCOMPLETE" in pair_classification(path)["blocking_reason_codes"]


def test_collection_resource_limit_blocks_instead_of_claiming_complete(tmp_path, monkeypatch):
    path, _ = make_manifest(
        tmp_path, records=[dict(gsis_id=A, espn_id="123"), dict(gsis_id=B, espn_id="123")]
    )
    monkeypatch.setattr(module, "MAX_STRUCTURED_RECORDS", 1)
    evidence = module.load_evidence(path)
    assert evidence["coverage"][0]["records_total"] == 2
    assert evidence["coverage"][0]["records_inspected"] == 1
    assert "EVIDENCE_SCOPE_INCOMPLETE" in pair_classification(path)["blocking_reason_codes"]


def test_hidden_identity_content_changes_fingerprint_and_keeps_reviewed_projection(tmp_path):
    path, manifest = make_manifest(tmp_path)
    ref = manifest["claims"][0]["evidence_refs"][0]
    ref["selected_fields"] = dict(gsis_id=A)
    save(path, manifest)
    first = module.load_evidence(path)
    data = json.dumps([dict(gsis_id=A, espn_id="456")]).encode()
    (tmp_path / "evidence.dat").write_bytes(data)
    manifest["artifacts"][0]["sha256"] = sha256(data).hexdigest()
    ref["record_fingerprint"] = digest(dict(gsis_id=A, espn_id="456"))
    save(path, manifest)
    second = module.load_evidence(path)
    assert first["external_evidence_fingerprint"] != second["external_evidence_fingerprint"]
    assert next(iter(second["records"].values()))["reference"]["selected_fields"] == dict(gsis_id=A)


def test_identity_inventory_deduplicates_projections_and_artifact_copies(tmp_path):
    path, manifest = split_fixture(tmp_path)
    copy_artifact = dict(manifest["artifacts"][0], artifact_id="copy")
    manifest["artifacts"].append(copy_artifact)
    save(path, manifest)
    original = path.read_bytes()
    first = module.load_evidence(path)
    second = module.load_evidence(path)
    assert len(first["identity_records"]) == 2
    assert first["external_evidence_fingerprint"] == second["external_evidence_fingerprint"]
    assert path.read_bytes() == original


def test_additional_uncited_historical_gsis_is_preserved_and_blocks_split(tmp_path):
    path, _ = split_fixture(
        tmp_path,
        [dict(gsis_id=A, espn_id="123"), correction(), dict(gsis_id="legacy-extra", espn_id="123")],
    )
    loaded = module.load_evidence(path)
    records, ids = module.relevant_identity_records(loaded, dict(gsis={A}, espn=set()))
    assert "legacy-extra" in ids["gsis"] and len(records) == 3
    assert_blocked(path)


def test_distinct_person_record_without_espn_keeps_historical_owner_in_candidate_scope(tmp_path):
    row = dict(historical_gsis_id="legacy", pending_gsis_id=A, distinct_persons=True)
    path, _ = split_fixture(
        tmp_path, [dict(gsis_id=A, espn_id="123"), row, correction()], indexes=(0, 1, 2)
    )
    engine = ReadEngine()
    engine.inputs["players"] = [7, 8]
    engine.inputs["mappings"] = [alias("espn", "123"), alias("gsis", "legacy", 8, 2)]
    report = discover(
        engine,
        source_id=1,
        selections=[dict(season=2024, ingestion_run_id=53)],
        candidate_ids=[A],
        evidence_manifest=path,
    )
    candidate = report["candidates"][0]
    assert candidate["canonical_ownership"] == [7, 8]
    assert "legacy" in candidate["investigated_identifiers"]["gsis"]
    assert candidate["disposition"] == "BLOCK"


def test_coverage_changes_affect_evidence_fingerprint(tmp_path, monkeypatch):
    path, _ = make_manifest(
        tmp_path, records=[dict(gsis_id=A, espn_id="123"), dict(gsis_id=B, espn_id="123")]
    )
    first = module.load_evidence(path)
    monkeypatch.setattr(module, "MAX_STRUCTURED_RECORDS", 1)
    second = module.load_evidence(path)
    assert first["external_evidence_fingerprint"] != second["external_evidence_fingerprint"]


def test_review_only_record_reference_has_no_dangling_identity_inventory(tmp_path):
    path, _ = make_manifest(tmp_path, records=[dict(name="Descriptive only")], category="E6")
    report = discover(
        ReadEngine(),
        source_id=1,
        selections=[dict(season=2024, ingestion_run_id=53)],
        candidate_ids=[A],
        evidence_manifest=path,
    )
    for reference in report["evidence_inventory"]["records"].values():
        assert reference["record_identity"] in report["evidence_inventory"]["identity_records"]
    assert "EVIDENCE_SCOPE_INCOMPLETE" in report["candidates"][0]["blocking_reason_codes"]


def test_cited_identifiers_disagreeing_with_claim_are_still_investigated(tmp_path):
    path, manifest = make_manifest(
        tmp_path, records=[dict(gsis_id=B, espn_id="456", note="reviewed")]
    )
    manifest["claims"][0]["evidence_refs"][0]["selected_fields"] = dict(note="reviewed")
    save(path, manifest)
    engine = ReadEngine()
    engine.inputs["players"] = [8]
    engine.inputs["mappings"] = [alias("gsis", B, 8), alias("espn", "456", 8, 2)]
    report = discover(
        engine,
        source_id=1,
        selections=[dict(season=2024, ingestion_run_id=53)],
        candidate_ids=[A],
        evidence_manifest=path,
    )
    candidate = report["candidates"][0]
    assert B in candidate["investigated_identifiers"]["gsis"]
    assert "456" in candidate["investigated_identifiers"]["espn"]
    assert candidate["canonical_ownership"] == [8]
    assert candidate["disposition"] == "BLOCK"
    assert "EVIDENCE_CLAIM_UNSUPPORTED" in candidate["blocking_reason_codes"]
