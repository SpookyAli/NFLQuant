"""Contradictory underlying observations, including correctly re-sealed evidence."""

import json
import shutil
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from nfl_quant.diagnostics.remediation_memory_comparison import campaign, cli, receipts
from nfl_quant.diagnostics.remediation_memory_comparison.contracts import ContractError
from nfl_quant.diagnostics.remediation_profiling.artifacts import (
    checksum,
    diagnostic_digest,
    read_json,
    write_json,
)
from nfl_quant.diagnostics.remediation_profiling.completion import outcome

from .conftest import ROOT
from .test_receipts import resign


def write(path, value):
    path.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")


@pytest.mark.parametrize(
    "mutation,reason",
    [
        ("retry", "RETRY"),
        ("launcher_bool", "PROCESS_IDENTITY"),
        ("worker_zero", "PROCESS_IDENTITY"),
        ("launcher_float", "PROCESS_IDENTITY"),
        ("sample_bool", "SAMPLE_IDENTITY"),
        ("sample_wrong", "SAMPLE_IDENTITY"),
        ("semantic", "SEMANTIC_OUTCOME"),
        ("monitor", "COMPLETION_FIELDS"),
        ("progression", "COMPLETION_FIELDS"),
        ("exit", "COMPLETION_FIELDS"),
        ("parent", "PARENT_OUTCOME"),
        ("auth_digest", "AUTHORIZATION_RECEIPT"),
        ("attempt_auth", "AUTHORIZATION_RECEIPT"),
        ("parent_origin", "PARENT_IMPORT_ORIGIN"),
        ("environment", "ATTEMPT_ENVIRONMENT"),
        ("physical", "ATTEMPT_HARDWARE"),
        ("os_usable", "ATTEMPT_HARDWARE"),
        ("pbp_report", "PBP_REPORT_ACCOUNTING"),
        ("unique", "DEPTH_LOAD_POPULATION"),
        ("query_rows", "DEPTH_ROW_ACCOUNTING"),
        ("sql_stage", "SQL_STAGE_TOTALS"),
        ("exhaustion", "PBP_EXHAUSTION"),
        ("pbp_bound", "PBP_BATCH_BOUNDS"),
    ],
)
def test_resealed_observations_fail_the_specific_underlying_gate(
    completed, tmp_path, mutation, reason
):
    root = tmp_path / "run"
    shutil.copytree(completed.paths[1], root)
    measurement = read_json(root / "worker/measurement_status.json")
    worker = read_json(root / "worker/worker_result.json")
    if mutation == "retry":
        measurement["retry_performed"] = True
    elif mutation.startswith("launcher_"):
        measurement["launcher_pid"] = True if mutation.endswith("bool") else 123.0
    elif mutation == "worker_zero":
        measurement["worker_pid"] = 0
    elif mutation.startswith("sample_"):
        value = read_json(root / "worker/memory_samples.json")
        value["samples"][0]["counter_pid"] = (
            True if mutation.endswith("bool") else measurement["worker_pid"] + 1
        )
        write(root / "worker/memory_samples.json", value)
    elif mutation == "semantic":
        worker["semantic_comparison_status"] = "REVIEW_REQUIRED"
        measurement.update(
            outcome(
                measurement_completed=True,
                termination_verified=True,
                resources="VERIFIED",
                custody="VERIFIED",
                semantic="REVIEW_REQUIRED",
                monitoring_verified=True,
            )
        )
    elif mutation == "monitor":
        measurement["monitoring_status"] = "UNVERIFIED"
    elif mutation == "progression":
        measurement["progression_eligible"] = False
    elif mutation == "exit":
        measurement["launcher_exit_code"] = 1
    elif mutation == "parent":
        write(root / "parent_outcome.json", dict(status=None, reason="PARENT_BINDING_FAILED"))
    elif mutation in ("auth_digest", "attempt_auth"):
        value = read_json(root / "authorization.json")
        value["authorization_digest" if mutation == "auth_digest" else "attempt_id"] = (
            "0" * 64 if mutation == "auth_digest" else "0" * 32
        )
        write(root / "authorization.json", value)
    elif mutation == "parent_origin":
        value = read_json(root / "parent_custody.json")
        value["initial"]["nfl_quant.diagnostics.remediation_memory_comparison.cli"] = (
            "src/nfl_quant/ingestion/hashing.py"
        )
        write(root / "parent_custody.json", value)
    elif mutation in ("environment", "physical", "os_usable"):
        value = read_json(root / "attempt_environment.json")
        if mutation == "environment":
            value["environment_digest"] = "0" * 64
        else:
            key = (
                "installed_physical_bytes" if mutation == "physical" else "os_usable_physical_bytes"
            )
            observed = value["initial"]["memory"][key]
            value["initial"]["memory"][key] = 1 if observed is None else observed + 1
        write(root / "attempt_environment.json", value)
    elif mutation in ("unique", "query_rows"):
        value = read_json(root / "worker/depth_metrics.json")
        if mutation == "unique":
            value["population"]["unique_retained_physical_records"] += 1
        else:
            # Preserve the bounded fetch histogram so the SQL-vs-retrieval check is exercised.
            q = value["queries"][1]
            q["rows"] += 1
            q["returned_counts"] = {"0": 1, "2": 1}
            q["max_returned"] = 2
            value["population"]["direct_rows"] += 1
        write(root / "worker/depth_metrics.json", value)
    elif mutation in ("pbp_report", "sql_stage"):
        value = read_json(root / "worker/stage_metrics.json")
        if mutation == "pbp_report":
            value["populations"]["pbp"]["counts"]["eligible_run_versions"] += 1
        else:
            value["sql_totals_by_stage"]["S19"]["rows"] += 1
        write(root / "worker/stage_metrics.json", value)
    else:
        from nfl_quant.diagnostics.remediation_profiling.metrics import batch_summary

        value = read_json(root / "worker/pbp_batch_metrics.json")
        if mutation == "exhaustion":
            value["batches"].pop()
        else:
            value["batches"][0]["rows"] = 2001
        value = batch_summary(SimpleNamespace(batches=value["batches"]))
        write(root / "worker/pbp_batch_metrics.json", value)
    measurement["worker"] = worker
    write(root / "worker/worker_result.json", worker)
    write(root / "worker/measurement_status.json", measurement)
    resign(root)
    with pytest.raises(ContractError, match=reason):
        receipts.verify(root)


@contextmanager
def preserve_run_and_terminal(root, terminal):
    saved = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    before = terminal.read_bytes()
    try:
        yield
    finally:
        for path, data in saved.items():
            path.write_bytes(data)
        terminal.write_bytes(before)


@pytest.mark.parametrize("population", ["gsis", "espn", "unique"])
def test_cross_arm_population_difference_blocks_even_coherent_last_receipt(completed, population):
    root = completed.paths[-1]
    terminal = root.parent / "terminal.json"
    with preserve_run_and_terminal(root, terminal):
        depth = read_json(root / "worker/depth_metrics.json")
        if population == "unique":
            depth["population"]["unique_retained_physical_records"] += 1
            stages = read_json(root / "worker/stage_metrics.json")
            stages["populations"]["unique_retained_physical_depth_records"] += 1
            stages["populations"]["crosswalk"] += 1
            write(root / "worker/stage_metrics.json", stages)
        else:
            for row in depth["queries"] if population == "gsis" else depth["queries"][2:]:
                row[population + "_seed_digest"] = "0" * 64
        write(root / "worker/depth_metrics.json", depth)
        write(root / "artifact_inventory.json", receipts.inventory(root))
        body = receipts.derive(root, completed.receipts[-1]["finalization_elapsed_seconds"])
        assert body["complete"]  # Locally consistent; campaign equivalence must still reject it.
        body["artifact_inventory_sha256"] = checksum(root / "artifact_inventory.json")
        body["receipt_fingerprint"] = diagnostic_digest(body)
        write(root / "receipt.json", body)
        record = read_json(terminal)
        record["receipt_fingerprint"] = body["receipt_fingerprint"]
        write(terminal, record)
        result = receipts.compare(completed.campaign)
        assert result["status"] == "SEMANTIC_MISMATCH"


def test_finalization_violation_seal_and_verify_reconstruct_identical_status(
    manifest, tmp_path, monkeypatch
):
    path, root = tmp_path / "manifest.json", tmp_path / "failed-campaign"
    write_json(path, manifest)
    campaign.create(path, root)
    original = receipts.seal

    def over_budget(output, *, started):
        monkeypatch.setattr(receipts, "time", SimpleNamespace(perf_counter=lambda: started + 900))
        return original(output, started=started)

    monkeypatch.setattr(cli, "seal", over_budget)
    value = cli.run(
        path, "original", 1, None, ROOT, expected_purpose="synthetic", campaign_root=root
    )
    assert value["status"] == "RESOURCE_LIFECYCLE_FAILURE" and not value["complete"]
    assert value["semantic"] is value["population"] is value["metrics"] is None
    assert receipts.verify(root / "attempts/01/run") == value
    with campaign.ownership(root), pytest.raises(ContractError, match="INELIGIBLE"):
        campaign.reserve(root, manifest, "candidate", 2)


@pytest.mark.parametrize(
    "field",
    ["raw_versions", "matching", "complete", "diagnostics", "evaluations", "limits", "sql_bool"],
)
def test_all_registered_pbp_coverage_surfaces_are_reconciled(completed, field):
    from nfl_quant.diagnostics.remediation_memory_comparison.reconciliation import populations

    root = completed.paths[0] / "worker"
    depth = read_json(root / "depth_metrics.json")
    stages = read_json(root / "stage_metrics.json")
    sql = read_json(root / "sql_summary.json")["queries"]
    batch = read_json(root / "pbp_batch_metrics.json")
    report = read_json(root / "discovery_report.json")
    pbp = stages["populations"]["pbp"]
    if field in ("raw_versions", "matching"):
        pbp["counts"][
            "raw_versions_inspected" if field == "raw_versions" else "matching_field_occurrences"
        ] += 1
    elif field == "complete":
        pbp["complete"] = not pbp["complete"]
    elif field == "diagnostics":
        pbp["diagnostics"] = ["PBP_QUERY_FAILED"]
    elif field == "evaluations":
        pbp["field_state_evaluations"] += 1
    elif field == "limits":
        pbp["limits"]["batch_size"] = 2001
    else:
        sql["Q_DEPTH_weekly_direct"]["calls"] = True
    with pytest.raises(
        ContractError,
        match="SQL_COUNTERS_INVALID" if field == "sql_bool" else "PBP_REPORT_ACCOUNTING",
    ):
        populations(depth, stages, sql, batch, report)
