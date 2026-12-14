"""Fresh contained synthetic receipts plus mutations re-sealed over inconsistent evidence."""

import json
import shutil

import pytest

from nfl_quant.diagnostics.remediation_memory_comparison import receipts
from nfl_quant.diagnostics.remediation_memory_comparison.contracts import ContractError
from nfl_quant.diagnostics.remediation_profiling.artifacts import (
    checksum,
    diagnostic_digest,
    read_json,
)


def resign(root):
    inv = receipts.inventory(root)
    (root / "artifact_inventory.json").write_text(
        json.dumps(inv, sort_keys=True, separators=(",", ":")) + "\n"
    )
    receipt = read_json(root / "receipt.json")
    receipt["artifact_inventory_sha256"] = checksum(root / "artifact_inventory.json")
    receipt.pop("receipt_fingerprint")
    receipt["receipt_fingerprint"] = diagnostic_digest(receipt)
    (root / "receipt.json").write_text(
        json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n"
    )


def test_fresh_contained_workers_and_synthetic_comparison(completed):
    for path, receipt in zip(completed.paths, completed.receipts, strict=True):
        assert receipt["complete"], (path, receipt["status"], receipt["reasons"])
        assert receipts.verify(path) == receipt
        assert receipt["semantic"]["fingerprints"]["plan_fingerprint"]
    result = receipts.compare(completed.campaign)
    assert result["status"] == "SYNTHETIC_ONLY" and not result["production_performance_verified"]
    assert not result["automatic_progression"] and not result["operational_apply_authorized"]


@pytest.mark.parametrize(
    "mutation",
    [
        "receipt_status",
        "complete_flag",
        "resource_count",
        "termination",
        "monitor_complete",
        "source_fingerprint",
        "observer_count",
        "scope",
        "options_metrics",
        "rows",
        "native_sample",
        "import_origin",
        "missing",
        "extra",
        "path_escape",
        "seal",
        "nested_reserved",
        "arm",
        "ordinal",
        "mode",
        "limits",
        "pbp_accounting",
    ],
)
def test_resealed_inconsistent_evidence_cannot_pass(completed, tmp_path, mutation):
    root = tmp_path / "changed"
    shutil.copytree(completed.paths[1], root)
    if mutation in ("receipt_status", "complete_flag"):
        p = root / "receipt.json"
        value = read_json(p)
        value["complete"] = False if mutation == "complete_flag" else value["complete"]
        value["status"] = "ACCEPTED" if mutation == "receipt_status" else value["status"]
        p.write_text(json.dumps(value))
    elif mutation == "missing":
        (root / "worker/depth_metrics.json").unlink()
    elif mutation == "extra":
        (root / "unexpected.json").write_text("{}")
    elif mutation == "nested_reserved":
        (root / "worker/receipt.json").write_text("{}")
    elif mutation == "seal":
        p = root / "receipt.json"
        value = read_json(p)
        value["receipt_fingerprint"] = "0" * 64
        p.write_text(json.dumps(value))
        with pytest.raises(ContractError):
            receipts.verify(root)
        return
    elif mutation == "path_escape":
        inv = read_json(root / "artifact_inventory.json")
        inv[0]["path"] = "../outside.json"
        (root / "artifact_inventory.json").write_text(json.dumps(inv))
        with pytest.raises(ContractError):
            receipts.verify(root)
        return
    else:
        name = {
            "resource_count": "measurement_status",
            "arm": "worker_result",
            "ordinal": "worker_result",
            "mode": "worker_result",
            "limits": "measurement_status",
            "pbp_accounting": "pbp_batch_metrics",
            "termination": "measurement_status",
            "monitor_complete": "measurement_status",
            "source_fingerprint": "semantic_receipt",
            "observer_count": "semantic_receipt",
            "scope": "semantic_receipt",
            "options_metrics": "depth_metrics",
            "rows": "depth_metrics",
            "native_sample": "memory_samples",
            "import_origin": "custody_final",
        }[mutation]
        p = root / "worker" / (name + ".json")
        value = read_json(p)
        if mutation == "arm":
            value["arm"] = "original"
        elif mutation == "ordinal":
            value["ordinal"] = 3
        elif mutation == "mode":
            value["mode"] = "detailed"
        elif mutation == "limits":
            value["limits"]["process_mib"] += 1
        elif mutation == "pbp_accounting":
            value["batches"][0]["execute_seconds"] += 0.001
            value["batches"][0]["wall_seconds"] += 0.001
        elif mutation == "resource_count":
            value["resource_reconciliation"]["native_peak_working_set_bytes"] += 1
        elif mutation == "termination":
            value["process_tree_termination_verified"] = False
        elif mutation == "monitor_complete":
            value["complete"] = False
        elif mutation == "source_fingerprint":
            value["fingerprints"]["snapshot_fingerprint"] = "0" * 64
        elif mutation == "observer_count":
            value["fingerprints"]["source_rows"] += 1
        elif mutation == "scope":
            value["source_id"] = 1
        elif mutation == "options_metrics":
            value["queries"][0]["max_requested"] = 2001
        elif mutation == "rows":
            value["queries"][0]["rows"] += 1
        elif mutation == "native_sample":
            value["samples"][0]["private_bytes"] = (
                max(sample["private_bytes"] for sample in value["samples"]) + 1
            )
        elif mutation == "import_origin":
            value["origins"]["nfl_quant.core.players.synchronization.source"] = (
                "src/nfl_quant/ingestion/hashing.py"
            )
        p.write_text(json.dumps(value))
    resign(root)
    with pytest.raises((ContractError, ValueError)):
        receipts.verify(root)


@pytest.mark.parametrize("mutation", ["short", "duplicate", "reorder"])
def test_comparison_cannot_cherry_pick_or_relabel_protocol(completed, mutation):
    paths = list(completed.paths)
    if mutation == "short":
        paths.pop()
    elif mutation == "duplicate":
        paths[-1] = paths[0]
    else:
        paths[0], paths[1] = paths[1], paths[0]
    with pytest.raises(ContractError):
        receipts.compare(paths)


def test_incomplete_artifacts_can_only_have_incomplete_receipt(completed, tmp_path):
    root = tmp_path / "incomplete"
    shutil.copytree(completed.paths[0], root)
    (root / "worker/discovery_report.json").unlink()
    derived = receipts.derive(root, completed.receipts[0]["finalization_elapsed_seconds"])
    assert not derived["complete"] and derived["status"] == "INCOMPLETE_PROTOCOL"
