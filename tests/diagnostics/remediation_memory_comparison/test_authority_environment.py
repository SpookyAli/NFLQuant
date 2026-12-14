"""No live acceptance evidence is fabricated: missing/synthetic references fail closed."""

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from nfl_quant.diagnostics.remediation_memory_comparison import (
    authority,
    bindings,
    campaign,
    environment,
)
from nfl_quant.diagnostics.remediation_memory_comparison.cli import run
from nfl_quant.diagnostics.remediation_memory_comparison.contracts import ContractError
from nfl_quant.diagnostics.remediation_profiling.artifacts import (
    diagnostic_digest,
    read_json,
    write_json,
)

from .conftest import ROOT


@pytest.mark.parametrize(
    "mutation", ["review", "manifest", "diagnostic", "campaign", "integration"]
)
def test_missing_or_changed_review_and_integration_binding_is_rejected(manifest, mutation):
    value = copy.deepcopy(manifest)
    value["purpose"] = "live"
    record = dict(
        contract=authority.REVIEW,
        review_reference="review-unit-test",
        manifest_digest=diagnostic_digest(value),
        campaign_id="1" * 32,
        diagnostic_identity=authority.diagnostic_identity(value),
        integration_evidence=None,
    )
    if mutation == "review":
        record.pop("review_reference")
    elif mutation == "manifest":
        record["manifest_digest"] = "0" * 64
    elif mutation == "diagnostic":
        record["diagnostic_identity"] = {}
    elif mutation == "campaign":
        record["campaign_id"] = "2" * 32
    with pytest.raises(ContractError):
        authority.reviewed(value, "1" * 32, record)


def test_synthetic_evidence_cannot_be_offered_as_integration_acceptance(manifest, tmp_path):
    # Deliberately SYNTHETIC, never an invented accepted MEM-02C receipt.
    path = tmp_path / "synthetic-only.json"
    evidence = dict(
        contract=authority.INTEGRATION,
        purpose="synthetic",
        status="SYNTHETIC_ONLY",
        review_reference="test-only",
        diagnostic_identity=authority.diagnostic_identity(manifest),
        original_sha256="0" * 64,
        candidate_sha256="0" * 64,
        database_verification={},
    )
    write_json(path, evidence)
    from nfl_quant.diagnostics.remediation_profiling.artifacts import checksum

    reference = dict(
        contract=authority.INTEGRATION,
        path=str(path),
        sha256=checksum(path),
        review_reference="test-only",
        diagnostic_identity=authority.diagnostic_identity(manifest),
    )
    with pytest.raises(ContractError, match="ACCEPTANCE_REQUIRED"):
        authority.integration(reference, manifest)


@pytest.mark.parametrize(
    "location", ["source", "settings", "historical", "acceptance", "env", "git"]
)
def test_prohibited_output_paths_are_rejected(manifest, location):
    paths = dict(
        source=Path(manifest["arms"]["candidate"]["root"]) / "src/new.json",
        settings=Path(manifest["settings_root"]) / "config/new.json",
        historical=Path(manifest["archives"]["historical_root"]) / "new.json",
        acceptance=Path(manifest["archives"]["acceptance_root"]) / "new.json",
        env=ROOT / "tmp/.env/new.json",
        git=ROOT / "tmp/.git/new.json",
    )
    with pytest.raises(ContractError, match="OUTPUT_INSIDE"):
        authority.output_path(paths[location], manifest)


def test_public_output_creation_is_exclusive_and_preserves_existing_bytes(tmp_path):
    path = tmp_path / "receipt.json"
    authority.exclusive_json(path, dict(status="failed"))
    saved = path.read_bytes()
    with pytest.raises(FileExistsError):
        authority.exclusive_json(path, dict(status="replacement"))
    assert path.read_bytes() == saved


def test_hardware_environment_is_bound_and_unavailable_is_explicit(manifest, monkeypatch):
    changed = copy.deepcopy(manifest)
    changed["environment"]["local_identity"]["cpu_logical_count"] = -1
    with pytest.raises(ContractError, match="ENVIRONMENT_CHANGED"):
        bindings.validate(changed)
    monkeypatch.setattr(
        environment,
        "memory",
        lambda: dict(
            installed_physical_bytes=None,
            os_usable_physical_bytes=None,
            available_physical_bytes=None,
            available_virtual_bytes=None,
            limitation="TEST_UNAVAILABLE",
        ),
    )
    value = environment.attempt_observation()
    assert value["memory"]["available_virtual_bytes"] is None
    assert value["memory"]["limitation"] == "TEST_UNAVAILABLE"
    assert value["scheduling_guidance_mib"] == 22528 and not value["scheduling_guidance_is_guard"]


def test_parent_origin_is_checked_before_campaign_reservation(manifest, tmp_path, monkeypatch):
    import sys

    path = tmp_path / "manifest.json"
    write_json(path, manifest)
    root = tmp_path / "campaign"
    campaign.create(path, root)
    monkeypatch.setitem(
        sys.modules,
        "nfl_quant.diagnostics.substituted",
        SimpleNamespace(__file__=str(tmp_path / "other.py")),
    )
    with pytest.raises(ContractError, match="IMPORT_ORIGIN_MISMATCH"):
        run(path, "original", 1, None, ROOT, expected_purpose="synthetic", campaign_root=root)
    assert list((root / "attempts").iterdir()) == []


def test_synthetic_public_artifacts_have_no_live_credentials_or_acceptance(completed):
    for root in completed.paths:
        public = read_json(root / "authorization.json")
        assert public["purpose"] == "synthetic" and public["integration_evidence"] is None
        assert public["authorization_content"] is None and public["authorization_digest"] is None
        text = json.dumps(public).lower()
        assert not any(
            s in text
            for s in ("password", "postgresql://", "credentials", "secret", "database_url")
        )


@pytest.mark.parametrize(
    "contract", ["remediation_memory_comparison_v1", "remediation_memory_comparison_v1_1"]
)
def test_old_comparative_receipts_are_explicitly_rejected_without_rewriting(tmp_path, contract):
    from nfl_quant.diagnostics.remediation_memory_comparison.receipts import verify

    path = tmp_path / "receipt.json"
    write_json(path, dict(contract=contract))
    saved = path.read_bytes()
    with pytest.raises(ContractError, match="OLDER_COMPARATIVE_CONTRACT_REJECTED"):
        verify(tmp_path)
    assert path.read_bytes() == saved


@pytest.mark.parametrize("installed_available", [True, False, None])
def test_installed_ram_is_not_inferred_from_os_usable_ram(monkeypatch, installed_available):
    from unittest.mock import Mock

    def status(pointer):
        pointer._obj.total = 32 * 2**20
        pointer._obj.available = 16 * 2**20
        pointer._obj.available_virtual = 64 * 2**20
        return 1

    def installed(pointer):
        pointer._obj.value = 64 * 1024
        return int(installed_available)

    fake = SimpleNamespace(GlobalMemoryStatusEx=Mock(side_effect=status))
    if installed_available is not None:
        fake.GetPhysicallyInstalledSystemMemory = Mock(side_effect=installed)
    monkeypatch.setattr(environment, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(environment.ctypes, "WinDLL", lambda *a, **kw: fake, raising=False)
    value = environment.memory()
    assert value["os_usable_physical_bytes"] == 32 * 2**20
    assert value["available_physical_bytes"] == 16 * 2**20
    assert value["available_virtual_bytes"] == 64 * 2**20
    assert value["installed_physical_bytes"] == (64 * 2**20 if installed_available else None)
    assert value["limitation"] == (
        None if installed_available else "INSTALLED_PHYSICAL_MEMORY_UNAVAILABLE"
    )


def test_unavailable_os_memory_does_not_invent_usable_memory(monkeypatch):
    from unittest.mock import Mock

    def installed(pointer):
        pointer._obj.value = 64 * 1024
        return 1

    fake = SimpleNamespace(
        GlobalMemoryStatusEx=Mock(return_value=0),
        GetPhysicallyInstalledSystemMemory=Mock(side_effect=installed),
    )
    monkeypatch.setattr(environment, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(environment.ctypes, "WinDLL", lambda *a, **kw: fake, raising=False)
    value = environment.memory()
    assert value["installed_physical_bytes"] == 64 * 2**20
    assert value["os_usable_physical_bytes"] is None
    assert value["available_physical_bytes"] is None
    assert value["available_virtual_bytes"] is None
    assert value["limitation"] == "MEMORY_OBSERVATION_UNAVAILABLE"
