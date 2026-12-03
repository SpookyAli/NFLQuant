"""Synthetic supported patterns and conservative refusal of incomplete evidence."""

import pytest

from nfl_quant.core.players.remediation.classification import classify
from nfl_quant.core.players.remediation.contracts import digest
from nfl_quant.core.players.remediation.evidence import load_evidence

from .conftest import A, B, alias, make_manifest, save


def local(aliases=()):
    return dict(aliases=list(aliases), records=[], identifiers=dict(gsis=[A], espn=["123"]))


def deps():
    return dict(unresolved_dependency_surfaces=[], verified_relational_dependencies=[])


@pytest.mark.parametrize("kind", ["GSIS_ESPN_PAIR", "ESPN_OWNERSHIP"])
def test_verified_attachment_requires_identifier_bearing_evidence(tmp_path, kind):
    path, _ = make_manifest(tmp_path, claim_type=kind)
    result = classify(A, local([alias("espn", "123")]), load_evidence(path), deps())
    assert result["disposition"] == "POTENTIAL_ATTACH_VERIFIED_GSIS"
    assert not result["operationally_authorized"] and result["requires_operator_review"]


def test_verified_ordinary_onboarding(tmp_path):
    path, _ = make_manifest(
        tmp_path,
        claim_type="NO_ADDITIONAL_IDENTITY_CONFLICT_FOUND",
        records=[
            dict(gsis_id=A, no_additional_identity_conflict_found=True, investigation_complete=True)
        ],
    )
    result = classify(A, local(), load_evidence(path), deps())
    assert result["disposition"] == "ROUTE_TO_SYNCHRONIZATION"
    assert any("duplicate" in u for u in result["uncertainties"])


@pytest.mark.parametrize(
    "change",
    ["name", "incomplete", "legacy_alias", "unreviewed", "dependency", "invalid", "source"],
)
def test_blocked_candidates(tmp_path, change):
    path, manifest = make_manifest(tmp_path)
    aliases = [alias("espn", "123")]
    dependencies, codes, gsis = deps(), [], A
    if change == "name":
        manifest["artifacts"][0]["evidence_category"] = "E6"
    elif change == "incomplete":
        manifest["claims"][0]["limitations"] = ["unresolved"]
    elif change == "legacy_alias":
        aliases.append(alias("gsis", "legacy", index=2))
    elif change == "unreviewed":
        manifest["claims"][0]["review_status"] = "incomplete"
    elif change == "dependency":
        dependencies["unresolved_dependency_surfaces"] = ["external"]
    elif change == "invalid":
        gsis = "invalid"
    else:
        codes = ["SOURCE_INTEGRITY_FAILURE"]
    save(path, manifest)
    result = classify(gsis, local(aliases), load_evidence(path), dependencies, codes)
    assert result["disposition"] == "BLOCK" and result["blocking_reason_codes"]


def test_existing_compatible_ownership_noop(tmp_path):
    path, _ = make_manifest(tmp_path)
    result = classify(
        A, local([alias("espn", "123"), alias("gsis", A, index=2)]), load_evidence(path), deps()
    )
    assert result["disposition"] == "NO_OP"


@pytest.mark.parametrize(
    "category,code",
    [
        ("functional_dependency_rows", "FUNCTIONAL_DEPENDENCY_EXISTS"),
        ("alias_dependency_rows", "ALIAS_DEPENDENCY_EXISTS"),
    ],
)
def test_existing_dependencies_block_attachment(tmp_path, category, code):
    path, _ = make_manifest(tmp_path)
    dependencies = deps()
    dependencies["verified_relational_dependencies"] = [
        dict(
            referenced_table="player_external_id" if category.startswith("alias") else "player",
            category=category,
            counts=[dict(target_id=1 if category.startswith("alias") else 7, matching_rows=1)],
        )
    ]
    result = classify(A, local([alias("espn", "123")]), load_evidence(path), dependencies)
    assert result["disposition"] == "BLOCK" and code in result["blocking_reason_codes"]


def test_verified_split_needs_separate_ownership_and_distinct_person_support(tmp_path):
    records = [
        dict(gsis_id=A, espn_id="123"),
        dict(
            historical_gsis_id="legacy",
            pending_gsis_id=A,
            distinct_persons=True,
            espn_id="123",
            corrected_gsis_id=A,
            supersedes_historical_pair=True,
        ),
    ]
    path, manifest = make_manifest(
        tmp_path, records=records, claim_type="ESPN_OWNERSHIP", category="E5"
    )
    base = manifest["claims"][0]
    for kind in ("DISTINCT_PERSONS", "CONTRADICTION_RESOLUTION"):
        manifest["claims"].append(
            dict(
                base,
                claim_id=kind,
                claim_type=kind,
                applicable_identifiers=dict(gsis=[A, "legacy"], espn=["123"]),
                evidence_refs=[
                    dict(
                        artifact_id="fixture",
                        record_locator="/1",
                        selected_fields=records[1],
                        record_fingerprint=digest(records[1]),
                    )
                ],
            )
        )
    save(path, manifest)
    result = classify(
        A,
        local([alias("espn", "123"), alias("gsis", "legacy", index=2)]),
        load_evidence(path),
        deps(),
    )
    assert result["disposition"] == "POTENTIAL_SPLIT_MISLINKED_IDENTITY"
    manifest["claims"] = manifest["claims"][1:]
    save(path, manifest)
    result = classify(
        A,
        local([alias("espn", "123"), alias("gsis", "legacy", index=2)]),
        load_evidence(path),
        deps(),
    )
    assert result["disposition"] == "BLOCK"
    assert "ESPN_OWNERSHIP_UNCONFIRMED" in result["blocking_reason_codes"]


def test_external_contradictions_are_preserved_and_block(tmp_path):
    path, _ = make_manifest(tmp_path)
    item = local([alias("espn", "123")])
    item["records"] = [dict(gsis_id=A, espn_id="123"), dict(gsis_id=B, espn_id="123")]
    result = classify(A, item, load_evidence(path), deps())
    assert "EVIDENCE_CONTRADICTION" in result["blocking_reason_codes"]


def test_other_claim_sharing_espn_is_not_ignored(tmp_path):
    path, manifest = make_manifest(
        tmp_path, records=[dict(gsis_id=A, espn_id="123"), dict(gsis_id=B, espn_id="123")]
    )
    base = manifest["claims"][0]
    row = dict(gsis_id=B, espn_id="123")
    manifest["claims"].append(
        dict(
            base,
            claim_id="other",
            applicable_identifiers=dict(gsis=[B], espn=["123"]),
            evidence_refs=[
                dict(
                    artifact_id="fixture",
                    record_locator="/1",
                    selected_fields=row,
                    record_fingerprint=digest(row),
                )
            ],
        )
    )
    save(path, manifest)
    result = classify(A, local([alias("espn", "123")]), load_evidence(path), deps())
    assert "EVIDENCE_CONTRADICTION" in result["blocking_reason_codes"]


def test_onboarding_attestation_cannot_cover_an_unreferenced_person(tmp_path):
    path, manifest = make_manifest(
        tmp_path,
        claim_type="NO_ADDITIONAL_IDENTITY_CONFLICT_FOUND",
        records=[
            dict(gsis_id=A, no_additional_identity_conflict_found=True, investigation_complete=True)
        ],
    )
    manifest["claims"][0]["applicable_identifiers"]["gsis"].append(B)
    save(path, manifest)
    assert classify(B, local(), load_evidence(path), deps())["disposition"] == "BLOCK"
