"""Content verification rejects labels, source population drift and substituted origins."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from nfl_quant.diagnostics.remediation_memory_comparison.authority import authorization
from nfl_quant.diagnostics.remediation_memory_comparison.bindings import import_origins, validate
from nfl_quant.diagnostics.remediation_memory_comparison.cli import parser
from nfl_quant.diagnostics.remediation_memory_comparison.contracts import (
    BASE,
    ContractError,
    load_json,
)


@pytest.mark.parametrize(
    "mutation",
    [
        "original_commit",
        "candidate_commit",
        "tree",
        "blob",
        "production_delta",
        "missing_source",
        "extra_source",
        "raw_bytes",
        "diagnostic",
        "mode",
        "scope",
        "filter",
        "archive",
        "limits",
        "protocol",
        "extra_field",
    ],
)
def test_changed_manifest_rejected(changed_manifest, mutation):
    m = changed_manifest
    if mutation == "original_commit":
        m["arms"]["original"]["production_commit"] = "0" * 40
    elif mutation == "candidate_commit":
        m["arms"]["candidate"]["production_commit"] = BASE
    elif mutation == "tree":
        m["arms"]["candidate"]["execution_tree"] = "0" * 40
    elif mutation == "blob":
        m["arms"]["candidate"]["production"][0]["git_blob"] = "0" * 40
    elif mutation == "production_delta":
        m["permitted_delta"]["candidate_sha256"] = "0" * 64
    elif mutation == "missing_source":
        m["arms"]["candidate"]["production"].pop()
    elif mutation == "extra_source":
        m["arms"]["candidate"]["production"].append(dict(path="extra.py"))
    elif mutation == "raw_bytes":
        m["arms"]["candidate"]["production"][0]["sha256"] = "0" * 64
    elif mutation == "diagnostic":
        m["arms"]["candidate"]["diagnostics"][0]["sha256"] = "0" * 64
    elif mutation == "mode":
        m["mode"] = "unwrapped"
    elif mutation == "scope":
        m["scope"]["source_id"] = 1
    elif mutation == "filter":
        m["scope"]["candidate_filter"] = []
    elif mutation == "archive":
        m["archives"]["historical_sha256"] = "0" * 64
    elif mutation == "limits":
        m["limits"]["wall_seconds"] = 901
    elif mutation == "protocol":
        m["protocol"]["memory_ratio"] = 0.9
    else:
        m["skip_provenance"] = True
    with pytest.raises(ContractError):
        validate(m)


def test_import_origin_mismatch_is_detected(manifest, monkeypatch, tmp_path):
    monkeypatch.setitem(
        sys.modules,
        "nfl_quant.substituted",
        SimpleNamespace(__file__=str(tmp_path / "substituted.py")),
    )
    with pytest.raises(ContractError, match="IMPORT_ORIGIN_MISMATCH"):
        import_origins(manifest, "candidate")


def test_changed_diagnostic_bytes_after_preflight(manifest):
    path = (
        Path(manifest["arms"]["original"]["root"])
        / "src/nfl_quant/diagnostics/remediation_memory_comparison/__init__.py"
    )
    saved = path.read_bytes()
    try:
        path.write_bytes(saved + b"\n# changed after preflight\n")
        with pytest.raises(ContractError):
            validate(manifest)
    finally:
        path.write_bytes(saved)
    validate(manifest)


def test_live_manifest_cannot_use_unresolved_working_tree_identities(changed_manifest):
    changed_manifest["purpose"] = "live"
    with pytest.raises(ContractError):
        validate(changed_manifest)


def test_no_default_live_or_generic_dispatch_flags():
    with pytest.raises(SystemExit):
        parser().parse_args([])
    with pytest.raises(SystemExit):
        parser().parse_args(["measure", "--manifest", "x"])
    with pytest.raises(SystemExit):
        parser().parse_args(["preflight", "--manifest", "x", "--skip-provenance"])


def test_live_authorization_requires_reviewed_identity_and_complete_flags(manifest):
    with pytest.raises(ContractError):
        authorization(manifest, {}, dict(review=None), "0" * 32, "original", 1)


@pytest.mark.parametrize("data", ['{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}'])
def test_ambiguous_json_is_rejected(tmp_path, data):
    path = tmp_path / "ambiguous.json"
    path.write_text(data)
    with pytest.raises(ContractError):
        load_json(path)


@pytest.mark.parametrize("mutation", ["missing", "extra", "unauthorized_bytes"])
def test_actual_source_population_and_delta_are_checked(manifest, mutation):
    # This is the NEW disposable QA clone, never a preserved worktree or candidate source.
    root = Path(manifest["arms"]["original"]["root"])
    path = root / "src/nfl_quant/__init__.py"
    extra = root / "src/nfl_quant/unexpected_mem02b_fixture.py"
    saved = path.read_bytes()
    try:
        if mutation == "missing":
            path.unlink()
        elif mutation == "extra":
            extra.write_text("# synthetic negative fixture\n")
        else:
            path.write_bytes(saved + b"\n# unauthorized fixture delta\n")
        with pytest.raises(ContractError):
            validate(manifest)
    finally:
        path.write_bytes(saved)
        if extra.exists():
            extra.unlink()
    validate(manifest)


def test_substituted_import_cannot_point_at_another_allowed_module(manifest, monkeypatch):
    wrong = Path(manifest["arms"]["candidate"]["root"]) / "src/nfl_quant/ingestion/hashing.py"
    monkeypatch.setitem(sys.modules, "nfl_quant.substituted", SimpleNamespace(__file__=str(wrong)))
    with pytest.raises(ContractError, match="IMPORT_ORIGIN_MISMATCH"):
        import_origins(manifest, "candidate")
