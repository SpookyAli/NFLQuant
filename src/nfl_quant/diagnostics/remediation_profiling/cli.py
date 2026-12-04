"""Default no-database preflight; explicit modes and budgets for future live work."""

import argparse
import importlib.metadata
import platform
import sys
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from .artifacts import (
    DiagnosticError,
    archive,
    inventory,
    new_output,
    provenance,
    read_json,
    semantic_compare,
    write_json,
)
from .resources import Limits, WindowsProcess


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
    for name in ("wall-seconds", "process-mib", "available-mib", "sample-ms"):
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
    if not all(v is not None for v in values):
        if live:
            raise DiagnosticError("EXPLICIT_LIVE_LIMITS_REQUIRED")
        # Synthetic QA values only; never an accepted production budget.
        limits = Limits(60, 2048, 64, 25)
        origin = "SYNTHETIC_QA_DEFAULTS_NOT_PRODUCTION_BUDGETS"
    else:
        limits = Limits(*values)
        origin = "OPERATOR_SUPPLIED_NOT_ACCEPTED_PRODUCTION_BUDGETS"
    if args.mode == "targeted":
        if (
            not args.reviewed_profile
            or not args.review_confirmed
            or args.diagnostic != "pbp-batches"
        ):
            raise DiagnosticError("TARGETED_REQUIRES_REVIEWED_PROFILE_AND_SELECTION")
        profile = read_json(args.reviewed_profile)
        if profile.get("mode") != "profile" or profile.get("complete") is not True:
            raise DiagnosticError("PRIOR_PROFILE_INCOMPLETE")
    elif args.reviewed_profile or args.review_confirmed or args.diagnostic:
        raise DiagnosticError("TARGETED_OPTIONS_REQUIRE_TARGETED_MODE")
    return limits, origin


def preflight(args, limits, origin):
    from .safety import no_database
    from .sql import Queries

    with no_database():
        source = provenance(args.repo_root)
        custody = archive(args.archive_root)
        counter = WindowsProcess()
        try:
            native = counter.sample()
        finally:
            counter.close()
        dependencies = {
            name: importlib.metadata.version(name)
            for name in ("SQLAlchemy", "psycopg", "pytest", "ruff")
        }
        return dict(
            complete=True,
            mode="preflight",
            database_engine_constructed=False,
            database_connection_opened=False,
            network_retrieval=False,
            provenance=source,
            archive=custody,
            limits=asdict(limits),
            limit_origin=origin,
            dependencies=dependencies,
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
            ),
        )


def execute(args):
    limits, origin = configuration(args)
    output = new_output(
        args.output or args.repo_root / "tmp" / ("profiling-" + uuid4().hex),
        args.repo_root,
        args.archive_root,
    )
    success = False
    try:
        environment = preflight(args, limits, origin)
        write_json(output / "preflight.json", environment)
        write_json(
            output / "environment.json",
            {k: environment[k] for k in ("python", "platform", "dependencies", "provenance")},
        )
        if args.mode == "preflight":
            summary = dict(
                complete=True, mode="preflight", status="PROF-01 PASS", live_executed=False
            )
        else:
            from .supervisor import spawn

            job = dict(
                repo=str(args.repo_root.resolve()),
                archive=str(args.archive_root.resolve()),
                settings_root=str(args.settings_root.resolve()),
            )
            if args.mode == "self-test":
                results = []
                for detailed, label in (
                    (False, "unwrapped"),
                    (False, "minimal"),
                    (True, "instrumented"),
                ):
                    results.append(
                        spawn(
                            dict(
                                job,
                                mode="synthetic",
                                detailed=detailed,
                                unwrapped=label == "unwrapped",
                            ),
                            output / label,
                            limits,
                        )
                    )
                    if not results[-1]["complete"]:
                        raise DiagnosticError("SYNTHETIC_WORKER_INCOMPLETE")
                reference = read_json(output / "unwrapped/discovery_report.json")
                comparisons = {
                    label: semantic_compare(
                        read_json(output / label / "discovery_report.json"), reference
                    )
                    for label in ("minimal", "instrumented")
                }
                if not all(c["semantic_match"] for c in comparisons.values()):
                    raise DiagnosticError("SYNTHETIC_SEMANTICS_DIFFER")
                unwrapped, baseline, profile = (r["parent_total_wall_seconds"] for r in results)
                summary = dict(
                    complete=True,
                    mode="self-test",
                    status="SELF-TEST PASS",
                    live_executed=False,
                    comparisons=comparisons,
                    fresh_workers=3,
                    overhead=dict(
                        unwrapped_seconds=unwrapped,
                        minimal_seconds=baseline,
                        instrumented_seconds=profile,
                        delta_seconds=profile - unwrapped,
                        ratio=profile / unwrapped,
                        additional_stage_delta_seconds=profile - baseline,
                        interpretation=(
                            "Single synthetic triplet including startup/monitor; "
                            "NOT a live overhead estimate."
                        ),
                    ),
                )
                write_json(output / "self_test.json", summary)
            else:
                summary = spawn(
                    dict(job, mode=args.mode, detailed=args.mode != "baseline"),
                    output / "worker",
                    limits,
                )
                summary.update(mode=args.mode, live_executed=True, diagnostic=args.diagnostic)
                summary["status"] = "MEASUREMENT COMPLETE" if summary["complete"] else "INCOMPLETE"
        summary.update(limits=asdict(limits), limit_origin=origin)
        write_json(output / "profiling_summary.json", summary)
        success = summary["complete"]
    except BaseException:
        # Do not echo exception text, argument values, driver URLs or SQL params.
        if not (output / "profiling_summary.json").exists():
            write_json(
                output / "profiling_summary.json",
                dict(
                    complete=False, mode=args.mode, status="INCOMPLETE", error="DIAGNOSTIC_FAILURE"
                ),
            )
    finally:
        write_json(output / "artifact_inventory.json", inventory(output))
    print("PASS" if success else "INCOMPLETE", args.mode, str(output))
    return 0 if success else 1


def main(argv=None):
    # argparse emits only option usage for this parser; no secrets are ever accepted as inputs.
    try:
        return execute(parser().parse_args(argv))
    except SystemExit as exc:
        return exc.code
    except BaseException:
        print("INCOMPLETE CONFIGURATION_OR_OUTPUT_FAILURE")
        return 1


if __name__ == "__main__":
    sys.exit(main())
