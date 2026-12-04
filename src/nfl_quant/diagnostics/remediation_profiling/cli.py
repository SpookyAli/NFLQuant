"""Default no-database preflight; sealed completion and explicit future live modes."""

import argparse
import importlib.metadata
import platform
import sys
import time
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from .artifacts import (
    CustodyFailure,
    DiagnosticError,
    capture_custody,
    checksum,
    compare_custody,
    diagnostic_digest,
    inventory,
    new_output,
    read_json,
    semantic_compare,
    verify_inventory,
    write_json,
)
from .catalog import REPORTS
from .completion import WORKER_ARTIFACTS, outcome, reconcile, verify_prior_profile
from .resources import Limits, ResourceGateFailure, WindowsProcess


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        raise DiagnosticError("INVALID_ARGUMENTS")


def parser():
    result = SafeParser(description=__doc__)
    result.add_argument(
        "mode",
        nargs="?",
        choices=("preflight", "self-test", "baseline", "profile", "targeted"),
        default="preflight",
    )
    result.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[4])
    result.add_argument("--settings-root", type=Path, default=Path.cwd())
    result.add_argument(
        "--archive-root",
        type=Path,
        default=Path.cwd() / "outputs/player_identity/acceptance/cp3363",
    )
    result.add_argument("--output", type=Path)
    for name in ("wall-seconds", "process-mib", "available-mib", "sample-ms", "startup-seconds"):
        result.add_argument("--" + name, type=float)
    result.add_argument("--reviewed-profile", type=Path)
    result.add_argument("--review-confirmed", action="store_true")
    result.add_argument("--diagnostic", choices=("pbp-batches",))
    return result


def configuration(args):
    values = [args.wall_seconds, args.process_mib, args.available_mib, args.sample_ms]
    live = args.mode in {"baseline", "profile", "targeted"}
    if any(v is not None for v in values) and not all(v is not None for v in values):
        raise DiagnosticError("ALL_FOUR_RESOURCE_LIMITS_REQUIRED")
    if live and (not all(v is not None for v in values) or args.startup_seconds is None):
        raise DiagnosticError("EXPLICIT_LIVE_LIMITS_AND_STARTUP_TIMEOUT_REQUIRED")
    limits = Limits(
        *(values if all(v is not None for v in values) else [60, 2048, 64, 25]),
        startup_seconds=10 if args.startup_seconds is None else args.startup_seconds,
    )
    origin = (
        "OPERATOR_SUPPLIED_NOT_ACCEPTED_PRODUCTION_BUDGETS"
        if all(v is not None for v in values)
        else "SYNTHETIC_QA_DEFAULTS_NOT_PRODUCTION_BUDGETS"
    )
    if args.mode == "targeted":
        if (
            not args.reviewed_profile
            or not args.review_confirmed
            or args.diagnostic != "pbp-batches"
        ):
            raise DiagnosticError("TARGETED_REQUIRES_REVIEWED_PROFILE_AND_SELECTION")
    elif args.reviewed_profile or args.review_confirmed or args.diagnostic:
        raise DiagnosticError("TARGETED_OPTIONS_REQUIRE_TARGETED_MODE")
    return limits, origin


def preflight(args, limits, origin):
    from .safety import no_database
    from .sql import Queries

    with no_database():
        binding = capture_custody(args.repo_root, args.archive_root)
        counter = WindowsProcess()
        try:
            native = counter.sample()
        finally:
            counter.close()
        return dict(
            complete=True,
            mode="preflight",
            database_engine_constructed=False,
            database_connection_opened=False,
            network_retrieval=False,
            provenance=binding["provenance"],
            archive=binding["archive"],
            input_binding=binding,
            limits=asdict(limits),
            limit_origin=origin,
            dependencies={
                name: importlib.metadata.version(name)
                for name in ("SQLAlchemy", "psycopg", "pytest", "ruff")
            },
            python=platform.python_version(),
            platform=platform.system(),
            native_counters=native,
            query_inventory=Queries().inventory(),
            capabilities=dict(
                native_windows_memory=True,
                process_cpu=True,
                stage_timing=True,
                sql_execute_envelopes=True,
                result_consumption=True,
                server_cpu=False,
                python_allocations=False,
                whole_discovery_tracemalloc=False,
                containment="suspended-launcher Windows Job Object",
            ),
        )


def finalize(
    args,
    output,
    limits,
    origin,
    binding,
    measurement,
    workers,
    started,
    *,
    error=None,
    clock=time.perf_counter,
):
    """Finalize substantive artifacts, then publish one completion seal. No self-hash cycle."""
    write_json(output / "measurement_summary.json", measurement)
    custody_status, final_binding = "UNVERIFIED", None
    try:
        if binding is not None:
            final_binding = capture_custody(args.repo_root, args.archive_root)
            compare_custody(final_binding, binding)
            custody_status = "VERIFIED"
        if (
            any(w["input_custody_status"] == "FAILED" for w in workers)
            or error == "CUSTODY_FAILURE"
        ):
            custody_status = "FAILED"
        elif workers and any(w["input_custody_status"] != "VERIFIED" for w in workers):
            custody_status = "UNVERIFIED"
    except BaseException:
        custody_status = "FAILED"
    write_json(
        output / "custody_verification.json",
        dict(
            expected_binding=binding,
            final_binding=final_binding,
            status=custody_status,
            boundaries=["parent_initial", "worker_initial", "worker_final", "parent_final"],
        ),
    )
    write_json(output / "artifact_inventory.json", inventory(output))
    inventory_sha = checksum(output / "artifact_inventory.json")
    input_fingerprint = diagnostic_digest(binding)
    sealed_binding = None
    try:
        if binding is not None:
            sealed_binding = capture_custody(args.repo_root, args.archive_root)
            compare_custody(sealed_binding, binding)
        verify_inventory(output)
    except BaseException:
        custody_status = "FAILED"
    # This check occurs AFTER custody verification and artifact hashing/persistence.
    observations, required = {}, []
    violations = list(measurement.get("prestart_resource_violations", []))
    for index, worker in enumerate(workers):
        for name, value in worker["observations"].items():
            observations[f"{index}:{name}"] = value
        required.extend([f"{index}:last_parent", f"{index}:worker_final"])
        violations.extend(worker["resource_reconciliation"]["violations"])
    resources = reconcile(limits, clock() - started, observations, violations, required=required)
    if not workers:
        resources["status"] = (
            "NOT_APPLICABLE"
            if args.mode == "preflight" and error is None and not resources["violations"]
            else resources["status"]
            if resources["violations"]
            else "UNVERIFIED"
        )
    semantic = measurement.get("semantic_comparison_status", "NOT_AVAILABLE")
    folders = ("unwrapped", "minimal", "instrumented") if args.mode == "self-test" else ("worker",)
    artifacts_present = bool(workers) and all(
        (output / folder / name).is_file() for folder in folders for name in WORKER_ARTIFACTS
    )
    summary = outcome(
        measurement_completed=artifacts_present
        and all(w["measurement_completed"] for w in workers),
        termination_verified=bool(workers)
        and all(w["worker_termination_verified"] for w in workers),
        resources=resources["status"],
        custody=custody_status,
        semantic=semantic,
        monitoring_verified=bool(workers)
        and all(w["monitoring_status"] == "VERIFIED" for w in workers)
        and error is None,
    )
    if (
        args.mode == "preflight"
        and error is None
        and custody_status == "VERIFIED"
        and resources["status"] == "NOT_APPLICABLE"
    ):
        summary.update(
            complete=True,
            status="PREFLIGHT_PASS",
            exit_code=0,
            progression_eligible=False,
            worker_termination_verified=None,
            monitoring_status="NOT_APPLICABLE",
            semantic_comparison_status="NOT_APPLICABLE",
        )
    if args.mode == "self-test":
        summary["progression_eligible"] = False
    summary.update(
        mode=args.mode,
        workload_kind="live"
        if args.mode in {"baseline", "profile", "targeted"}
        else "synthetic"
        if workers
        else "none",
        live_executed=args.mode in {"baseline", "profile", "targeted"} and bool(workers),
        error=error,
        measurement_artifacts_status=(
            "VERIFIED"
            if artifacts_present
            else "NOT_APPLICABLE"
            if args.mode == "preflight"
            else "INCOMPLETE"
        ),
        limits=asdict(limits),
        limit_origin=origin,
        resource_reconciliation=resources,
        observations=observations,
        required_resource_observations=required,
        input_binding_fingerprint=input_fingerprint,
        final_input_binding=sealed_binding,
        artifact_inventory_sha256=inventory_sha,
        elapsed_scope="through final reconciliation after substantive I/O; seal write excluded",
        archive_root=str(args.archive_root.resolve()),
        reference_report=REPORTS[0],
    )
    summary["summary_fingerprint"] = diagnostic_digest(summary)
    # Seal is excluded from its own inventory and binds that inventory plus all gate fields.
    write_json(output / "profiling_summary.json", summary)
    return summary


def _execute(args):
    limits, origin = configuration(args)
    output = new_output(
        args.output or args.repo_root / "tmp" / ("profiling-" + uuid4().hex),
        args.repo_root,
        args.archive_root,
    )
    started, lease, attempted = time.perf_counter(), None, False
    binding, workers, error = None, [], None
    measurement = dict(mode=args.mode, semantic_comparison_status="NOT_AVAILABLE")
    try:
        if args.mode in {"baseline", "profile", "targeted"}:
            from .lifecycle import SingleFlight

            lease = SingleFlight(args.settings_root, uuid4().hex)
        environment = preflight(args, limits, origin)
        binding = environment["input_binding"]
        write_json(output / "preflight.json", environment)
        write_json(
            output / "environment.json",
            {k: environment[k] for k in ("python", "platform", "dependencies", "provenance")},
        )
        if args.mode == "targeted":
            measurement["prior_profile_review"] = verify_prior_profile(
                args.reviewed_profile, binding, review_confirmed=args.review_confirmed
            )
        if args.mode != "preflight":
            from .supervisor import spawn

            job = dict(
                repo=str(args.repo_root.resolve()),
                archive=str(args.archive_root.resolve()),
                settings_root=str(args.settings_root.resolve()),
                input_binding=binding,
            )
            if args.mode == "self-test":
                for detailed, label in (
                    (False, "unwrapped"),
                    (False, "minimal"),
                    (True, "instrumented"),
                ):
                    attempted = True
                    workers.append(
                        spawn(
                            dict(
                                job,
                                mode="synthetic",
                                detailed=detailed,
                                unwrapped=label == "unwrapped",
                            ),
                            output / label,
                            limits,
                            started=started,
                        )
                    )
                    if not workers[-1]["complete"]:
                        break
                if len(workers) == 3 and all(w["complete"] for w in workers):
                    reference = read_json(output / "unwrapped/discovery_report.json")
                    comparisons = {
                        label: semantic_compare(
                            read_json(output / label / "discovery_report.json"), reference
                        )
                        for label in ("minimal", "instrumented")
                    }
                    unwrapped, minimal, detailed = (w["parent_total_wall_seconds"] for w in workers)
                    measurement.update(
                        comparisons=comparisons,
                        fresh_workers=3,
                        semantic_comparison_status="MATCH"
                        if all(c["semantic_match"] for c in comparisons.values())
                        else "REVIEW_REQUIRED",
                        overhead=dict(
                            unwrapped_seconds=unwrapped,
                            minimal_seconds=minimal,
                            instrumented_seconds=detailed,
                            delta_seconds=detailed - unwrapped,
                            ratio=detailed / unwrapped,
                            additional_stage_delta_seconds=detailed - minimal,
                            interpretation=(
                                "One synthetic triplet including startup/custody/monitor; "
                                "not a live overhead estimate."
                            ),
                        ),
                    )
                write_json(output / "self_test.json", measurement)
                measurement["workers"] = workers
            else:
                attempted = True
                worker = spawn(
                    dict(job, mode=args.mode, detailed=args.mode != "baseline"),
                    output / "worker",
                    limits,
                    lease=lease,
                    started=started,
                )
                workers.append(worker)
                measurement.update(
                    worker=worker, semantic_comparison_status=worker["semantic_comparison_status"]
                )
    except ResourceGateFailure as exc:
        error, attempted = "INITIAL_RESOURCE_VIOLATION", False
        measurement.update(
            prestart_resource_violations=exc.violations,
            initial_system_floor_observation=exc.observation,
        )
    except CustodyFailure:
        error = "CUSTODY_FAILURE"
    except BaseException:
        error = "DIAGNOSTIC_FAILURE"
    try:
        summary = finalize(
            args, output, limits, origin, binding, measurement, workers, started, error=error
        )
    finally:
        if lease is not None:
            lease.close(
                verified_cleanup=(
                    not attempted
                    or bool(workers)
                    and all(
                        w["process_tree_termination_verified"] and w["worker_termination_verified"]
                        for w in workers
                    )
                )
            )
    print(summary["status"], args.mode, str(output))
    return summary["exit_code"]


def execute(args):
    if args.mode in {"preflight", "self-test"}:
        from .safety import no_database

        with no_database():
            return _execute(args)
    return _execute(args)


def main(argv=None):
    try:
        return execute(parser().parse_args(argv))
    except SystemExit as exc:
        return exc.code
    except BaseException:
        print("INCOMPLETE CONFIGURATION_OR_OUTPUT_FAILURE")
        return 1


if __name__ == "__main__":
    sys.exit(main())
