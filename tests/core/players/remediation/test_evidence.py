"""Verified byte custody, strict record locators and exact projections."""

from hashlib import sha256

import pytest

from nfl_quant.core.players.remediation import evidence
from nfl_quant.core.players.remediation.contracts import DiscoveryError, digest

from .conftest import make_manifest, save


@pytest.mark.parametrize("media", ["text/csv", "application/json"])
def test_supported_formats(tmp_path, media):
    path, _ = make_manifest(tmp_path, media=media)
    loaded = evidence.load_evidence(path)
    assert loaded["records"] and loaded["external_evidence_fingerprint"]


@pytest.mark.parametrize(
    "mutation,code",
    [
        ("missing", "EVIDENCE_MISSING"),
        ("hash", "EVIDENCE_HASH_MISMATCH"),
        ("traversal", "EVIDENCE_CLAIM_UNSUPPORTED"),
        ("absolute", "EVIDENCE_CLAIM_UNSUPPORTED"),
        ("locator", "EVIDENCE_RECORD_NOT_FOUND"),
        ("projection", "EVIDENCE_PROJECTION_MISMATCH"),
        ("record_hash", "EVIDENCE_HASH_MISMATCH"),
    ],
)
def test_evidence_failures(tmp_path, mutation, code):
    path, manifest = make_manifest(tmp_path)
    artifact, ref = manifest["artifacts"][0], manifest["claims"][0]["evidence_refs"][0]
    if mutation == "missing":
        artifact["relative_path"] = "missing"
    elif mutation == "hash":
        artifact["sha256"] = "f" * 64
    elif mutation == "traversal":
        artifact["relative_path"] = "../escape"
    elif mutation == "absolute":
        artifact["relative_path"] = str(path.resolve())
    elif mutation == "locator":
        ref["record_locator"] = "/99"
    elif mutation == "projection":
        ref["selected_fields"]["espn_id"] = "0123"
    else:
        ref["record_fingerprint"] = "f" * 64
    save(path, manifest)
    with pytest.raises(DiscoveryError, match=code):
        evidence.load_evidence(path)


def test_replaced_file_parses_only_verified_bytes(tmp_path, monkeypatch):
    path, _ = make_manifest(tmp_path)
    original = evidence.parse_artifact

    def replace(data, media):
        (tmp_path / "evidence.dat").write_text('[{"gsis_id":"WRONG"}]')
        return original(data, media)

    monkeypatch.setattr(evidence, "parse_artifact", replace)
    assert evidence.load_evidence(path)["records"]


@pytest.mark.parametrize("content", [b"a,a\n1,2\n", b"a,b\n1\n", b"\n", b'a,b\n"unclosed'])
def test_bad_csv_headers_or_rows(content):
    with pytest.raises(DiscoveryError):
        evidence.parse_artifact(content, "text/csv")


@pytest.mark.parametrize("locator", ["/01", "/-", "/~2", 0, None])
def test_invalid_json_locators(locator):
    with pytest.raises(DiscoveryError):
        evidence.record_at([{}], locator, "application/json")


def test_symlink_escape(tmp_path):
    target = tmp_path / "target"
    target.write_text("outside")
    link = tmp_path / "link"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("OS does not grant synthetic symlink creation")
    with pytest.raises(DiscoveryError):
        evidence.local_file(tmp_path.resolve(), "link")


def test_identifier_strings_are_not_normalized(tmp_path):
    path, manifest = make_manifest(tmp_path, records=[dict(gsis_id="legacy-001", espn_id="00123")])
    ref = manifest["claims"][0]["evidence_refs"][0]
    assert ref["record_fingerprint"] == digest(ref["selected_fields"])
    assert (
        evidence.load_evidence(path)["records"][digest(ref)]["reference"]["selected_fields"][
            "espn_id"
        ]
        == "00123"
    )


def test_changed_verified_content_changes_fingerprint(tmp_path):
    path, manifest = make_manifest(tmp_path)
    first = evidence.load_evidence(path)
    raw = b'[{"gsis_id":"00-0000001","espn_id":"123","note":"changed"}]'
    (tmp_path / "evidence.dat").write_bytes(raw)
    manifest["artifacts"][0]["sha256"] = sha256(raw).hexdigest()
    manifest["claims"][0]["evidence_refs"][0]["record_fingerprint"] = digest(
        dict(gsis_id="00-0000001", espn_id="123", note="changed")
    )
    save(path, manifest)
    assert (
        evidence.load_evidence(path)["external_evidence_fingerprint"]
        != first["external_evidence_fingerprint"]
    )
