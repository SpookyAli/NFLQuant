"""Contained worker: parent permission precedes all workload and operational settings."""

import importlib
import json
import sys
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path

from .artifacts import (
    CustodyFailure,
    capture_custody,
    compare_custody,
    read_json,
    semantic_compare,
    verify_implementation_bytes,
    write_json,
)
from .lifecycle import await_start, cancelled
from .metrics import Recorder, batch_summary
from .resources import WindowsProcess


def execute(job, output, binding):
    recorder, process, owner = Recorder(output), None, None
    result = dict(
        measurement_completed=False,
        error="WORKER_FAILURE",
        mode=job["mode"],
        input_custody_status="UNVERIFIED",
        semantic_comparison_status="NOT_AVAILABLE",
    )
    initial, final = None, None
    try:
        if (
            job["mode"] not in {"synthetic", "baseline", "profile", "targeted"}
            or type(job["detailed"]) is not bool
            or (job.get("unwrapped") and job["mode"] != "synthetic")
        ):
            raise ValueError("INVALID_PRIVATE_JOB")
        await_start(job, output, binding)
        verify_implementation_bytes(job["repo"], job["input_binding"]["provenance"])
        process = WindowsProcess()
        recorder.process = process
        with recorder.stage("S01"):
            for module in (
                "nfl_quant.core.players.remediation.discovery",
                "nfl_quant.core.players.identity",
                "nfl_quant.db.engine",
            ):
                importlib.import_module(module)
            from .instrumentation import instrument
            from .safety import no_database
            from .sql import Engine, Queries, live_engine
        synthetic = job["mode"] == "synthetic"
        with no_database() if synthetic else nullcontext():
            initial = capture_custody(job["repo"], job["archive"])
            compare_custody(initial, job["input_binding"])
            result["input_custody_status"] = "VERIFIED"
            cancelled(output)
            if synthetic:
                from .synthetic import SyntheticEngine, evidence, run

                fixture = SyntheticEngine()
                manifest = evidence(output)
                engine = fixture if job.get("unwrapped") else Engine(fixture, recorder)
            else:
                from nfl_quant.core.players.remediation.discovery import discover

                from .catalog import MANIFEST, REPORTS

                manifest = Path(job["archive"]) / MANIFEST
                with recorder.stage("S04"):
                    cancelled(output)
                    owner, engine = live_engine(recorder)
            cancelled(output)
            with (
                nullcontext()
                if job.get("unwrapped")
                else instrument(recorder, enabled=job["detailed"])
            ):
                with recorder.stage("DISCOVERY"):
                    if synthetic:
                        report = run(engine, manifest)
                    else:
                        custody = initial["archive"]
                        report = discover(
                            engine,
                            source_id=custody["source_id"],
                            selections=custody["selections"],
                            candidate_ids=custody["candidate_filter"],
                            evidence_manifest=manifest,
                        )
            if synthetic and not fixture.closed:
                raise RuntimeError("SYNTHETIC_CONNECTION_NOT_CLOSED")
            with recorder.stage("VALIDATION"):
                reference = report if synthetic else read_json(Path(job["archive"]) / REPORTS[0])
                comparison = semantic_compare(report, reference)
            write_json(output / "semantic_comparison.json", comparison)
            with recorder.stage("OUTPUT"):
                write_json(output / "discovery_report.json", report)
            write_json(
                output / "query_inventory.json",
                engine.queries.inventory() if isinstance(engine, Engine) else Queries().inventory(),
            )
            result.update(
                measurement_completed=True,
                error=None,
                semantic_comparison_status="MATCH"
                if comparison["semantic_match"]
                else "REVIEW_REQUIRED",
                protections=engine.verifications
                if isinstance(engine, Engine)
                else "synthetic accepted calls only",
                synthetic=synthetic,
                accepted_discovery_called=True,
            )
    except CustodyFailure:
        result.update(error="CUSTODY_FAILURE", input_custody_status="FAILED")
    except BaseException:
        result["error"] = "WORKER_FAILURE"
    finally:
        if owner is not None:
            owner.dispose()
        recorder.close_batch()
        write_json(output / "stage_metrics.json", recorder.stage_report())
        write_json(
            output / "sql_summary.json",
            dict(
                queries=dict(recorder.sql),
                interpretation=(
                    "Execute is client envelope, NOT server CPU. "
                    "Consumption may include buffering/driver work."
                ),
            ),
        )
        write_json(output / "pbp_batch_metrics.json", batch_summary(recorder))
        if initial is not None:
            try:
                final = capture_custody(job["repo"], job["archive"])
                compare_custody(final, job["input_binding"])
            except BaseException:
                result.update(error="CUSTODY_FAILURE", input_custody_status="FAILED")
        write_json(
            output / "custody_verification.json",
            dict(
                expected_binding=job["input_binding"],
                initial_binding=initial,
                final_binding=final,
                status=result["input_custody_status"],
            ),
        )
        result["last_worker_native_counters"] = process.sample() if process else None
        result["input_binding"] = job["input_binding"]
        write_json(output / "worker_result.json", result)
        if process:
            process.close()
    return 0 if result["measurement_completed"] and not result["error"] else 1


def main():
    path = Path(sys.argv[1]).resolve(strict=True)
    data = path.read_bytes()
    return execute(json.loads(data), path.parent, sha256(data).hexdigest())


if __name__ == "__main__":
    raise SystemExit(main())
