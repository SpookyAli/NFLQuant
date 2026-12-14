"""Checksummed run receipts and deterministic six-receipt acceptance; no status trust."""

import time
from pathlib import Path

from nfl_quant.diagnostics.remediation_profiling.artifacts import (
    checksum,
    diagnostic_digest,
    semantic_compare,
    write_json,
)
from nfl_quant.diagnostics.remediation_profiling.completion import outcome, reconcile
from nfl_quant.diagnostics.remediation_profiling.resources import Limits

from . import campaign
from .authority import authorization, diagnostic_identity
from .bindings import validate
from .contracts import CONTRACT, ORDER, evaluate, exact, number, ordinal, require
from .contracts import load_json as read_json
from .proxy import retrieval_gate
from .reconciliation import populations

WORKER_FILES = tuple(
    n + ".json"
    for n in (
        "worker_result",
        "measurement_status",
        "memory_samples",
        "discovery_report",
        "semantic_comparison",
        "semantic_receipt",
        "depth_metrics",
        "stage_metrics",
        "pbp_batch_metrics",
        "sql_summary",
        "custody_initial",
        "custody_final",
        "initial_resources",
    )
)
PUBLIC = {
    "manifest.json",
    "preflight.json",
    "custody_final.json",
    "parent_outcome.json",
    "attempt.json",
    "authorization.json",
    "parent_custody.json",
    "attempt_environment.json",
    *("worker/" + n for n in WORKER_FILES),
}
COUNTERS = {
    "working_set_bytes",
    "lifetime_peak_working_set_bytes",
    "private_bytes",
    "available_physical_bytes",
    "process_cpu_seconds",
}
PRECEDENCE = (
    "CUSTODY_FAILURE",
    "RESOURCE_LIFECYCLE_FAILURE",
    "RETRIEVAL_FAILURE",
    "SEMANTIC_MISMATCH",
    "INCOMPLETE_PROTOCOL",
)


def inventory(root):
    return [
        dict(path=p.relative_to(root).as_posix(), bytes=p.stat().st_size, sha256=checksum(p))
        for p in sorted(root.rglob("*"))
        if p.is_file()
        and p not in (root / "receipt.json", root / "artifact_inventory.json")
        and not any(part.startswith("_") for part in p.relative_to(root).parts)
    ]


def verify_inventory(root):
    entries = read_json(root / "artifact_inventory.json")
    require(
        isinstance(entries, list) and 0 < len(entries) <= len(PUBLIC), "ARTIFACT_POPULATION_INVALID"
    )
    seen = set()
    for e in entries:
        exact(e, ("path", "bytes", "sha256"))
        require(
            isinstance(e["path"], str) and e["path"] in PUBLIC and e["path"] not in seen,
            "ARTIFACT_PATH_INVALID",
        )
        seen.add(e["path"])
        p = root / e["path"]
        require(
            not p.is_symlink() and p.resolve(strict=True).is_relative_to(root),
            "ARTIFACT_PATH_INVALID",
        )
        require(
            type(e["bytes"]) is int
            and p.stat().st_size == e["bytes"]
            and checksum(p) == e["sha256"],
            "ARTIFACT_CHANGED",
        )
    require(entries == inventory(root), "ARTIFACT_POPULATION_CHANGED")
    return seen


def resources(measurement, worker, memory, limits):
    observations = measurement["observations"]
    require(
        observations["worker_final"] == worker["last_worker_native_counters"],
        "WORKER_COUNTERS_INCONSISTENT",
    )
    samples = memory["samples"]
    require(isinstance(samples, list) and 0 < len(samples) <= 100000, "NATIVE_SAMPLES_MISSING")
    extrema, last, violations = None, -1, []
    for sample in samples:
        elapsed = number(sample["elapsed_seconds"], positive=False)
        require(
            elapsed >= last
            and type(sample["counter_pid"]) is int
            and sample["counter_pid"] > 0
            and sample["counter_pid"] == measurement["worker_pid"],
            "SAMPLE_IDENTITY_MISMATCH",
        )
        last = elapsed
        native = {k: sample[k] for k in COUNTERS}
        checked = reconcile(limits, elapsed, dict(last_parent=native, worker_final=native))
        require(not checked["invalid_observations"], "INVALID_COUNTERS")
        violations.extend(checked["violations"])
        extrema = (
            native
            if extrema is None
            else {
                k: min(extrema[k], native[k])
                if k == "available_physical_bytes"
                else max(extrema[k], native[k])
                for k in COUNTERS
            }
        )
    require(
        observations["last_parent"] == {k: samples[-1][k] for k in COUNTERS}
        and observations["parent_extrema"] == extrema,
        "SAMPLE_EXTREMA_INCONSISTENT",
    )
    elapsed = number(measurement["resource_reconciliation"]["total_observed_elapsed_seconds"])
    require(elapsed >= last, "ELAPSED_TIME_INCONSISTENT")
    actual = reconcile(limits, elapsed, observations, violations)
    require(
        actual == measurement["resource_reconciliation"], "RESOURCE_RECONCILIATION_INCONSISTENT"
    )
    return actual


def derive(root, elapsed):
    """Recompute gates/metrics from artifacts, never copied top-level PASS fields."""
    manifest = read_json(root / "manifest.json")
    binding = validate(manifest)
    preflight = read_json(root / "preflight.json")
    exact(
        preflight,
        (
            "manifest_digest",
            "arm",
            "ordinal",
            "run_id",
            "purpose",
            "mode",
            "campaign_digest",
            "attempt_digest",
        ),
    )
    attempt = read_json(root / "attempt.json")
    campaign_root = Path(attempt["output"]).parents[2]
    registered, registered_manifest = campaign.load(campaign_root)
    require(diagnostic_digest(registered_manifest) == binding, "CAMPAIGN_MANIFEST_CHANGED")
    require(
        preflight["attempt_digest"] == diagnostic_digest(attempt)
        and preflight["campaign_digest"]
        == diagnostic_digest(registered)
        == attempt["campaign_digest"]
        and attempt["manifest_digest"] == binding
        and attempt["campaign_id"] == registered["campaign_id"],
        "ATTEMPT_BINDING_INCONSISTENT",
    )
    arm, index = preflight["arm"], preflight["ordinal"]
    ordinal(arm, index)
    require(
        preflight
        == dict(
            manifest_digest=binding,
            arm=arm,
            ordinal=index,
            run_id=preflight["run_id"],
            purpose=manifest["purpose"],
            mode=manifest["mode"],
            campaign_digest=preflight["campaign_digest"],
            attempt_digest=preflight["attempt_digest"],
        ),
        "PREFLIGHT_BINDING_INCONSISTENT",
    )
    require(
        isinstance(preflight["run_id"], str)
        and len(preflight["run_id"]) == 32
        and all(c in "0123456789abcdef" for c in preflight["run_id"]),
        "RUN_ID_INVALID",
    )
    expected_binding = dict(
        manifest_digest=binding,
        arm=arm,
        ordinal=index,
        run_id=preflight["run_id"],
        campaign_digest=preflight["campaign_digest"],
        attempt_digest=preflight["attempt_digest"],
    )
    base = dict(
        contract=CONTRACT,
        manifest_digest=binding,
        arm=arm,
        ordinal=index,
        run_id=preflight["run_id"],
        purpose=manifest["purpose"],
        mode=manifest["mode"],
        implementation=manifest["arms"][arm],
        campaign_digest=preflight["campaign_digest"],
        attempt_digest=preflight["attempt_digest"],
        campaign_id=attempt["campaign_id"],
        attempt_id=attempt["attempt_id"],
        population=None,
        automatic_progression=False,
        operational_apply_authorized=False,
        complete=False,
        status="INCOMPLETE_PROTOCOL",
        reasons=["MISSING_MEASUREMENT_ARTIFACTS"],
        metrics=None,
        resource_reconciliation=None,
        semantic=None,
        finalization_elapsed_seconds=number(elapsed, positive=False),
    )
    if (root / "parent_outcome.json").is_file():
        parent = read_json(root / "parent_outcome.json")
        exact(parent, ("status", "reason"))
        require(
            (parent["status"], parent["reason"])
            in (
                (None, None),
                ("CUSTODY_FAILURE", "PARENT_BINDING_FAILED"),
                ("RESOURCE_LIFECYCLE_FAILURE", "PARENT_OR_WORKER_FAILED"),
                ("RESOURCE_LIFECYCLE_FAILURE", "LEASE_RELEASE_UNVERIFIED"),
            ),
            "PARENT_OUTCOME_INVALID",
        )
        if parent["status"] is not None:
            base.update(status=parent["status"], reasons=[parent["reason"]])
            return base
    if not all((root / p).is_file() for p in PUBLIC):
        return base

    def read(n):
        return read_json(root / "worker" / (n + ".json"))

    w, m = read("worker_result"), read("measurement_status")
    require(
        all(type(m[k]) is int and m[k] > 0 for k in ("launcher_pid", "worker_pid"))
        and m["launcher_pid"] != m["worker_pid"],
        "PROCESS_IDENTITY_INVALID",
    )
    require(m["retry_performed"] is False, "RETRY_NOT_PERMITTED")
    require(
        type(w["measurement_completed"]) is bool
        and w["semantic_comparison_status"] in ("MATCH", "REVIEW_REQUIRED", "NOT_AVAILABLE"),
        "WORKER_OUTCOME_INVALID",
    )
    require(
        attempt["arm"] == arm
        and attempt["ordinal"] == index
        and attempt["attempt_id"] == attempt["run_id"] == preflight["run_id"],
        "ATTEMPT_BINDING_INCONSISTENT",
    )
    public_auth = read_json(root / "authorization.json")
    require(
        public_auth
        == attempt["authorization"]
        == authorization(
            manifest,
            public_auth["authorization_content"],
            registered,
            attempt["attempt_id"],
            arm,
            index,
        ),
        "AUTHORIZATION_RECEIPT_INCONSISTENT",
    )
    parent_custody = read_json(root / "parent_custody.json")
    require(
        parent_custody["diagnostic_identity"] == diagnostic_identity(manifest),
        "PARENT_IMPLEMENTATION_CHANGED",
    )
    allowed_parent = {
        e["path"]
        for e in manifest["arms"]["candidate"]["production"]
        + manifest["arms"]["candidate"]["diagnostics"]
    }
    for values in (parent_custody["initial"], parent_custody["final"]):
        require(
            isinstance(values, dict)
            and values
            and all(
                path in allowed_parent
                and path
                in (
                    "src/" + name.replace(".", "/") + ".py",
                    "src/" + name.replace(".", "/") + "/__init__.py",
                )
                for name, path in values.items()
            ),
            "PARENT_IMPORT_ORIGIN_MISMATCH",
        )
        require(
            values.get("nfl_quant.diagnostics.remediation_memory_comparison.cli")
            == "src/nfl_quant/diagnostics/remediation_memory_comparison/cli.py",
            "PARENT_IMPORT_ORIGIN_MISMATCH",
        )
    attempt_env = read_json(root / "attempt_environment.json")
    require(
        attempt_env["environment_digest"] == diagnostic_digest(manifest["environment"])
        and attempt_env["settings_root"] == manifest["settings_root"],
        "ATTEMPT_ENVIRONMENT_CHANGED",
    )
    start, end = attempt_env["initial"]["clock"], attempt_env["end"]
    require(
        campaign.utc(attempt["start"]["utc"])
        <= campaign.utc(start["utc"])
        <= campaign.utc(end["utc"])
        and attempt["start"]["monotonic"] <= number(start["monotonic"]) <= number(end["monotonic"]),
        "ATTEMPT_CHRONOLOGY_INVALID",
    )
    require(
        attempt_env["initial"]["database_credentials_resolved"] is False
        and attempt_env["initial"]["scheduling_guidance_mib"] == 22528
        and attempt_env["initial"]["scheduling_guidance_is_guard"] is False,
        "ENVIRONMENT_OBSERVATION_INVALID",
    )
    memory = attempt_env["initial"]["memory"]
    hardware_keys = ("installed_physical_bytes", "os_usable_physical_bytes")
    exact(
        memory,
        (*hardware_keys, "available_physical_bytes", "available_virtual_bytes", "limitation"),
    )
    for key in (*hardware_keys, "available_physical_bytes", "available_virtual_bytes"):
        require(
            memory[key] is None or (type(memory[key]) is int and memory[key] > 0),
            "ENVIRONMENT_OBSERVATION_INVALID",
        )
    require(
        all(memory[key] == manifest["environment"]["local_identity"][key] for key in hardware_keys),
        "ATTEMPT_HARDWARE_CHANGED",
    )
    initial_resources = read("initial_resources")
    require(
        type(initial_resources["available_physical_bytes"]) is int
        and initial_resources["available_physical_bytes"]
        >= manifest["limits"]["available_mib"] * 2**20,
        "INITIAL_MEMORY_GUARD_FAILED",
    )
    require(
        m["worker"] == w and m["input_binding"] == w["input_binding"] == expected_binding,
        "WORKER_BINDING_INCONSISTENT",
    )
    require(
        w["arm"] == arm
        and type(w["ordinal"]) is int
        and w["ordinal"] == index
        and w["mode"] == manifest["mode"]
        and w["purpose"] == manifest["purpose"],
        "WORKER_ROLE_INCONSISTENT",
    )
    require(m["limits"] == manifest["limits"], "RESOURCE_CONFIGURATION_CHANGED")
    custody = read_json(root / "custody_final.json")
    ci, cf = read("custody_initial"), read("custody_final")
    if (
        custody != dict(manifest_digest=binding)
        or ci != dict(manifest_digest=binding)
        or cf["manifest_digest"] != binding
        or w["input_custody_status"] != "VERIFIED"
    ):
        base.update(status="CUSTODY_FAILURE", reasons=["INPUT_CUSTODY_UNVERIFIED"])
        return base
    allowed = {
        e["path"]
        for e in manifest["arms"][arm]["production"] + manifest["arms"][arm]["diagnostics"]
    }
    origins = cf["origins"]
    require(
        isinstance(origins, dict)
        and origins
        and all(
            isinstance(name, str)
            and (name == "nfl_quant" or name.startswith("nfl_quant."))
            and path in allowed
            and path
            in (
                "src/" + name.replace(".", "/") + ".py",
                "src/" + name.replace(".", "/") + "/__init__.py",
            )
            for name, path in origins.items()
        ),
        "IMPORT_ORIGIN_MISMATCH",
    )
    for name in (
        "nfl_quant.core.players.synchronization.source",
        "nfl_quant.core.players.synchronization.plan",
        "nfl_quant.core.players.remediation.discovery",
        "nfl_quant.ingestion.hashing",
    ):
        require(
            origins.get(name) == "src/" + name.replace(".", "/") + ".py", "IMPORT_ORIGIN_MISMATCH"
        )
    limits = Limits(**manifest["limits"])
    worker_resources = resources(m, w, read("memory_samples"), limits)
    monitoring = m["startup_barrier_released"] is True and (
        (
            m["stop_reason"] is None
            and type(m["launcher_exit_code"]) is int
            and m["launcher_exit_code"] == 0
        )
        or m["stop_reason"] in worker_resources["violations"]
    )
    expected_summary = outcome(
        measurement_completed=w["measurement_completed"],
        termination_verified=m["worker_termination_verified"],
        resources=worker_resources["status"],
        custody=w["input_custody_status"],
        semantic=w["semantic_comparison_status"],
        monitoring_verified=monitoring,
    )
    require(
        all(type(m[k]) is type(v) and m[k] == v for k, v in expected_summary.items()),
        "COMPLETION_FIELDS_INCONSISTENT",
    )
    require(
        elapsed >= worker_resources["total_observed_elapsed_seconds"],
        "FINALIZATION_TIME_INCONSISTENT",
    )
    final_resources = reconcile(limits, elapsed, m["observations"], worker_resources["violations"])
    base["resource_reconciliation"] = final_resources
    lifecycle = (
        all(
            m[k] is True
            for k in (
                "worker_identity_verified",
                "startup_barrier_released",
                "process_tree_termination_verified",
                "worker_termination_verified",
            )
        )
        and m["termination_verification_basis"] == "job_empty_and_native_handle"
        and type(m["launcher_exit_code"]) is int
        and m["launcher_exit_code"] == 0
        and m["stop_reason"] is None
        and m["monitoring_status"] == "VERIFIED"
    )
    if final_resources["status"] != "VERIFIED" or not lifecycle:
        base.update(
            status="RESOURCE_LIFECYCLE_FAILURE", reasons=["RESOURCES_OR_TERMINATION_UNVERIFIED"]
        )
        return base
    depth = read("depth_metrics")
    if not retrieval_gate(depth, arm):
        base.update(status="RETRIEVAL_FAILURE", reasons=["INITIAL_DEPTH_CONTRACT_UNVERIFIED"])
        return base
    if w["measurement_completed"] is not True or w["error"] is not None:
        base.update(status="INCOMPLETE_PROTOCOL", reasons=["WORKLOAD_INCOMPLETE"])
        return base
    expected_protections = [
        sorted(
            ["readonly", "statement_timeout", "lock_timeout", "verify_readonly", "verify_isolation"]
        )
    ]
    require(w["protections"] == expected_protections, "POSTGRESQL_PROTECTIONS_UNVERIFIED")
    report = read("discovery_report")
    from nfl_quant.core.players.remediation.discovery_validation import validate_discovery

    validate_discovery(report)
    require(
        {k: report[k] for k in ("source_id", "selections", "candidate_filter")}
        == manifest["scope"],
        "REPORT_SCOPE_CHANGED",
    )
    comparison = read("semantic_comparison")
    from nfl_quant.diagnostics.remediation_profiling.catalog import REPORTS

    reference = (
        report
        if manifest["purpose"] == "synthetic"
        else read_json(Path(manifest["archives"]["historical_root"]) / REPORTS[0])
    )
    require(comparison == semantic_compare(report, reference), "SEMANTIC_COMPARISON_INCONSISTENT")
    semantic = read("semantic_receipt")
    fp = semantic["fingerprints"]
    exact(fp, ("snapshot_fingerprint", "plan_fingerprint", "source_rows", "candidate_count"))
    require(
        type(fp["source_rows"]) is int and type(fp["candidate_count"]) is int,
        "FINGERPRINT_COUNTS_INVALID",
    )
    require(
        fp["snapshot_fingerprint"] == report["source_snapshot_fingerprint"]
        and isinstance(fp["plan_fingerprint"], str)
        and len(fp["plan_fingerprint"]) == 64
        and all(c in "0123456789abcdef" for c in fp["plan_fingerprint"]),
        "FINGERPRINT_OBSERVER_INCONSISTENT",
    )
    require(
        fp["source_rows"] == report["counts"]["source_rows"]
        and fp["candidate_count"] == len(report["candidates"]),
        "FINGERPRINT_OBSERVER_COUNTS_CHANGED",
    )
    require(
        semantic
        == dict(
            fingerprints=fp,
            source_id=report["source_id"],
            selections=report["selections"],
            candidate_filter=report["candidate_filter"],
            discovery_fingerprint=report["discovery_fingerprint"],
            counts=report["counts"],
            safety=report["safety"],
            coverage_fingerprint=report["dependency_fingerprint"],
        ),
        "SEMANTIC_RECEIPT_INCONSISTENT",
    )
    expected_semantic = "MATCH" if comparison["semantic_match"] else "REVIEW_REQUIRED"
    require(
        w["semantic_comparison_status"] == m["semantic_comparison_status"] == expected_semantic,
        "SEMANTIC_OUTCOME_INCONSISTENT",
    )
    require(
        m["status"]
        == ("COMPLETE_MATCH" if comparison["semantic_match"] else "COMPLETE_REVIEW_REQUIRED")
        and m["progression_eligible"] is comparison["semantic_match"]
        and m["complete"] is True,
        "SEMANTIC_COMPLETION_INCONSISTENT",
    )
    base["semantic"] = semantic
    if not comparison["semantic_match"]:
        base.update(status="SEMANTIC_MISMATCH", reasons=["HISTORICAL_SEMANTIC_DIFFERENCE"])
        return base
    stages = read("stage_metrics")["metrics"]
    for name in ("DISCOVERY", "LOAD"):
        require(
            type(stages[name]["calls"]) is int
            and type(stages[name]["failures"]) is int
            and stages[name]["calls"] == 1
            and stages[name]["failures"] == 0,
            "TIMING_BOUNDARY_INCONSISTENT",
        )
    batches = read("pbp_batch_metrics")["batches"]
    sql = read("sql_summary")["queries"]
    base["population"] = populations(
        depth, read("stage_metrics"), sql, read("pbp_batch_metrics"), report
    )
    metrics = dict(
        native_peak=final_resources["native_peak_working_set_bytes"],
        private_peak=final_resources["sampled_private_byte_peak"],
        discovery=number(stages["DISCOVERY"]["inclusive_wall_seconds"]),
        load=number(stages["LOAD"]["inclusive_wall_seconds"]),
        pbp=number(sum(b["wall_seconds"] for b in batches)),
    )
    require(
        metrics["load"] <= metrics["discovery"] <= elapsed
        and metrics["pbp"] <= metrics["discovery"],
        "TIMING_BOUNDARY_INCONSISTENT",
    )
    base.update(complete=True, status="COMPLETE", reasons=[], metrics=metrics)
    return base


def seal(root, *, started):
    write_json(root / "artifact_inventory.json", inventory(root))
    verify_inventory(root)
    # Same reconstruction as verify, after final custody and substantive artifact I/O.
    validate(read_json(root / "manifest.json"))
    verify_inventory(root)
    inventory_identity = checksum(root / "artifact_inventory.json")
    elapsed = time.perf_counter() - started
    body = derive(root, elapsed)
    measurement_path = root / "worker/measurement_status.json"
    measurement = read_json(measurement_path) if measurement_path.is_file() else None
    limits = Limits(**read_json(root / "manifest.json")["limits"])
    verify_inventory(root)
    elapsed = time.perf_counter() - started
    body["finalization_elapsed_seconds"] = elapsed
    if body["resource_reconciliation"] is not None:
        final = reconcile(
            limits,
            elapsed,
            measurement["observations"],
            body["resource_reconciliation"]["violations"],
        )
        body["resource_reconciliation"] = final
        if final["status"] != "VERIFIED":
            body.update(
                complete=False,
                status="RESOURCE_LIFECYCLE_FAILURE",
                reasons=["RESOURCES_OR_TERMINATION_UNVERIFIED"],
                metrics=None,
                semantic=None,
                population=None,
            )
    body["artifact_inventory_sha256"] = inventory_identity
    body["receipt_fingerprint"] = diagnostic_digest(body)
    write_json(root / "receipt.json", body)
    return body


def verify(root):
    root = Path(root).resolve(strict=True)
    receipt = read_json(root / "receipt.json")
    require(receipt.get("contract") == CONTRACT, "OLDER_COMPARATIVE_CONTRACT_REJECTED")
    body = {k: v for k, v in receipt.items() if k != "receipt_fingerprint"}
    require(diagnostic_digest(body) == receipt["receipt_fingerprint"], "RECEIPT_SEAL_CHANGED")
    verify_inventory(root)
    require(
        receipt["artifact_inventory_sha256"] == checksum(root / "artifact_inventory.json"),
        "INVENTORY_IDENTITY_CHANGED",
    )
    recomputed = derive(root, receipt["finalization_elapsed_seconds"])
    recomputed["artifact_inventory_sha256"] = checksum(root / "artifact_inventory.json")
    require(recomputed == body, "RECEIPT_FIELDS_INCONSISTENT")
    campaign.check_receipt(root, receipt)
    return receipt


def compare(paths):
    require(isinstance(paths, (str, Path)), "REGISTERED_CAMPAIGN_REQUIRED")
    registered, manifest, records, predecessor = campaign.attempts(paths)
    require(len(records) == 6, "INCOMPLETE_PROTOCOL")
    paths = [Path(attempt["output"]) for attempt, terminal in records]
    receipts = [verify(p) for p in paths]
    require(len({r["run_id"] for r in receipts}) == 6, "DUPLICATE_MEASUREMENT")
    for i, r in enumerate(receipts, 1):
        require(r["ordinal"] == i and r["arm"] == ORDER[i - 1], "DUPLICATE_OR_REORDERED_RECEIPT")
    require(len({r["manifest_digest"] for r in receipts}) == 1, "COMPARISON_BINDINGS_DIFFER")
    for code in PRECEDENCE:
        if any(r["status"] == code for r in receipts):
            return dict(
                status=code,
                reasons=["ARM_GATE_FAILED"],
                automatic_progression=False,
                operational_apply_authorized=False,
            )
    first_report = read_json(Path(paths[0]) / "worker/discovery_report.json")
    first_fp = receipts[0]["semantic"]["fingerprints"]
    for p, r in zip(paths, receipts, strict=True):
        report = read_json(Path(p) / "worker/discovery_report.json")
        if (
            not semantic_compare(report, first_report)["semantic_match"]
            or r["semantic"]["fingerprints"] != first_fp
            or r["population"] != receipts[0]["population"]
        ):
            return dict(
                status="SEMANTIC_MISMATCH",
                reasons=["CROSS_ARM_SEMANTIC_DIFFERENCE"],
                automatic_progression=False,
                operational_apply_authorized=False,
            )
    rows = [dict(arm=r["arm"], ordinal=r["ordinal"], **r["metrics"]) for r in receipts]
    result = evaluate(rows)
    result.update(
        contract=CONTRACT,
        manifest_digest=receipts[0]["manifest_digest"],
        campaign_id=registered["campaign_id"],
        campaign_digest=diagnostic_digest(registered),
        campaign_terminal_digest=predecessor["terminal_digest"],
        receipt_identities=[r["receipt_fingerprint"] for r in receipts],
        observations=rows,
        purpose=receipts[0]["purpose"],
        real_measurements_completed=receipts[0]["purpose"] == "live",
        production_performance_verified=receipts[0]["purpose"] == "live"
        and result["status"] == "ACCEPTED",
    )
    if receipts[0]["purpose"] == "synthetic":
        result["criteria_status"] = result["status"]
        result["status"] = "SYNTHETIC_ONLY"
    return result
