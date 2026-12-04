"""Separate measured evidence, resource/custody gates, semantics and progression."""

import math
from pathlib import Path

from .artifacts import (
    CustodyFailure,
    DiagnosticError,
    diagnostic_digest,
    read_json,
    semantic_compare,
    verify_inventory,
)
from .catalog import REPORTS
from .resources import Limits

CONTRACT = "profiling_run_v1_1"
WORKER_ARTIFACTS = tuple(
    name + ".json"
    for name in (
        "stage_metrics",
        "memory_samples",
        "sql_summary",
        "pbp_batch_metrics",
        "query_inventory",
        "discovery_report",
        "semantic_comparison",
        "worker_result",
        "custody_verification",
        "measurement_status",
    )
)


def reconcile(limits, elapsed, observations, prior_violations=(), *, required=None):
    violations = list(dict.fromkeys(prior_violations))
    fields = {
        "working_set_bytes",
        "private_bytes",
        "lifetime_peak_working_set_bytes",
        "available_physical_bytes",
    }
    available, invalid = {}, []
    for name, value in observations.items():
        if value is None:
            continue
        if (
            not isinstance(value, dict)
            or any(type(value.get(k)) is not int or value[k] < 0 for k in fields)
            or type(value.get("process_cpu_seconds")) not in (int, float)
            or not math.isfinite(value["process_cpu_seconds"])
            or value["process_cpu_seconds"] < 0
        ):
            invalid.append(name)
        else:
            available[name] = value
    for sample in available.values():
        for reason in limits.violations(elapsed, sample):
            if reason not in violations:
                violations.append(reason)
    if elapsed >= limits.wall_seconds and "WALL_BUDGET" not in violations:
        violations.append("WALL_BUDGET")
    required = {"last_parent", "worker_final"} if required is None else set(required)
    established = required <= available.keys() and not invalid
    return dict(
        status="VIOLATED" if violations else "VERIFIED" if established else "UNVERIFIED",
        violations=violations,
        total_observed_elapsed_seconds=elapsed,
        available_observations=sorted(available),
        unavailable_observations=sorted(set(observations) - set(available)),
        invalid_observations=sorted(invalid),
        native_peak_working_set_bytes=max(
            (s["lifetime_peak_working_set_bytes"] for s in available.values()), default=None
        ),
        sampled_private_byte_peak=max(
            (s["private_bytes"] for s in available.values()), default=None
        ),
        private_peak_is_exact=False,
        hard_os_resource_enforcement=False,
    )


def outcome(
    *,
    measurement_completed,
    termination_verified,
    resources,
    custody,
    semantic,
    monitoring_verified=True,
):
    complete = (
        measurement_completed is True
        and termination_verified is True
        and resources == "VERIFIED"
        and custody == "VERIFIED"
        and monitoring_verified
    )
    if custody == "FAILED":
        status, code = "CUSTODY_FAILURE", 3
    elif not complete:
        status, code = "INCOMPLETE", 1
    elif semantic == "MATCH":
        status, code = "COMPLETE_MATCH", 0
    elif semantic == "REVIEW_REQUIRED":
        status, code = "COMPLETE_REVIEW_REQUIRED", 2
    else:
        status, code = "INCOMPLETE", 1
        complete = False
    return dict(
        contract_version=CONTRACT,
        measurement_completed=measurement_completed,
        worker_termination_verified=termination_verified,
        resource_reconciliation_status=resources,
        input_custody_status=custody,
        semantic_comparison_status=semantic,
        complete=complete,
        progression_eligible=complete and semantic == "MATCH",
        automatic_progression=False,
        status=status,
        exit_code=code,
        monitoring_status="VERIFIED" if monitoring_verified else "UNVERIFIED",
    )


def verify_prior_profile(path, expected_custody, *, review_confirmed, expected_kind="live"):
    """Integrity/consistency checks, not operator authentication or artifact signatures."""
    if review_confirmed is not True:
        raise DiagnosticError("TARGETED_REQUIRES_EXPLICIT_REVIEW")
    try:
        path = Path(path).resolve(strict=True)
        root = path.parent
        if path.name != "profiling_summary.json":
            raise CustodyFailure("PRIOR_PROFILE_SUMMARY_LOCATION_INVALID")
        summary = read_json(path)
        body = {k: v for k, v in summary.items() if k != "summary_fingerprint"}
        if diagnostic_digest(body) != summary["summary_fingerprint"]:
            raise CustodyFailure("PRIOR_PROFILE_SUMMARY_TAMPERED")
        if summary["artifact_inventory_sha256"] != verify_inventory(root):
            raise CustodyFailure("PRIOR_PROFILE_INVENTORY_MISMATCH")
        required_artifacts = {
            "preflight.json",
            "environment.json",
            "measurement_summary.json",
            "custody_verification.json",
            *("worker/" + name for name in WORKER_ARTIFACTS),
        }
        if {
            entry["path"] for entry in read_json(root / "artifact_inventory.json")
        } != required_artifacts:
            raise CustodyFailure("PRIOR_PROFILE_ARTIFACT_POPULATION_MISMATCH")
        if summary["mode"] != "profile" or summary["workload_kind"] != expected_kind:
            raise DiagnosticError("PRIOR_PROFILE_NOT_ELIGIBLE")
        measurement = read_json(root / "measurement_summary.json")
        preflight = read_json(root / "preflight.json")
        environment = read_json(root / "environment.json")
        custody = read_json(root / "custody_verification.json")
        worker = read_json(root / "worker/measurement_status.json")
        comparison = read_json(root / "worker/semantic_comparison.json")
        report = read_json(root / "worker/discovery_report.json")
        worker_custody = read_json(root / "worker/custody_verification.json")
        if read_json(root / "worker/worker_result.json") != worker["worker"]:
            raise CustodyFailure("PRIOR_PROFILE_WORKER_RESULT_MISMATCH")
        limits = Limits(**summary["limits"])
        resources = reconcile(
            limits,
            summary["resource_reconciliation"]["total_observed_elapsed_seconds"],
            summary["observations"],
            worker["resource_reconciliation"]["violations"],
            required=["0:last_parent", "0:worker_final"],
        )
        worker_resources = reconcile(
            limits,
            worker["resource_reconciliation"]["total_observed_elapsed_seconds"],
            worker["observations"],
            worker["resource_reconciliation"]["violations"],
        )
        if (
            resources != summary["resource_reconciliation"]
            or worker_resources != worker["resource_reconciliation"]
            or summary["observations"] != {"0:" + k: v for k, v in worker["observations"].items()}
            or summary["required_resource_observations"] != ["0:last_parent", "0:worker_final"]
            or not worker["worker_identity_verified"]
            or not worker["startup_barrier_released"]
            or not worker["process_tree_termination_verified"]
            or worker["stop_reason"] is not None
            or worker["launcher_exit_code"] != 0
            or worker["worker"]["synthetic"] != (expected_kind == "synthetic")
        ):
            raise DiagnosticError("PRIOR_PROFILE_LIFECYCLE_OR_RESOURCES_UNVERIFIED")
        expected_gates = outcome(
            measurement_completed=worker["measurement_completed"],
            termination_verified=worker["worker_termination_verified"],
            resources=resources["status"],
            custody=custody["status"],
            semantic="MATCH" if comparison["semantic_match"] else "REVIEW_REQUIRED",
            monitoring_verified=worker["monitoring_status"] == "VERIFIED",
        )
        if (
            summary["mode"] != "profile"
            or summary["workload_kind"] != expected_kind
            or measurement["mode"] != "profile"
            or measurement["worker"] != worker
            or summary["contract_version"] != CONTRACT
            or any(summary[k] != v for k, v in expected_gates.items())
            or not summary["progression_eligible"]
            or summary["measurement_artifacts_status"] != "VERIFIED"
        ):
            raise DiagnosticError("PRIOR_PROFILE_NOT_ELIGIBLE")
        if (
            preflight["input_binding"] != expected_custody
            or preflight["provenance"] != expected_custody["provenance"]
            or environment["provenance"] != expected_custody["provenance"]
            or custody["expected_binding"] != expected_custody
            or worker["input_binding"] != expected_custody
            or worker["worker"]["input_custody_status"] != "VERIFIED"
            or summary["input_binding_fingerprint"] != diagnostic_digest(expected_custody)
            or custody["final_binding"] != expected_custody
            or summary["final_input_binding"] != expected_custody
            or worker_custody["status"] != "VERIFIED"
            or any(
                worker_custody[k] != expected_custody
                for k in ("expected_binding", "initial_binding", "final_binding")
            )
            or worker["worker"]["input_binding"] != expected_custody
        ):
            raise CustodyFailure("PRIOR_PROFILE_PROVENANCE_MISMATCH")
        if (
            Path(summary["archive_root"]).resolve()
            != Path(expected_custody["archive"]["root"]).resolve()
            or summary["reference_report"] != REPORTS[0]
        ):
            raise CustodyFailure("PRIOR_PROFILE_REFERENCE_MISMATCH")
        reference = read_json(Path(expected_custody["archive"]["root"]) / REPORTS[0])
        verified = semantic_compare(report, reference)
        if comparison != verified or not verified["semantic_match"]:
            raise DiagnosticError("PRIOR_PROFILE_SEMANTIC_REVIEW_REQUIRED")
        return dict(
            summary_sha256=diagnostic_digest(summary),
            inventory_sha256=summary["artifact_inventory_sha256"],
            operator_review_asserted=True,
            operator_authenticated=False,
        )
    except CustodyFailure, DiagnosticError:
        raise
    except Exception as exc:
        raise CustodyFailure("PRIOR_PROFILE_UNVERIFIED") from exc
