"""Private subprocess entry point; fixed safe failure codes, no exception output."""

import importlib
import os
import sys
from contextlib import nullcontext
from pathlib import Path

from .artifacts import read_json, semantic_compare, write_json
from .metrics import Recorder, batch_summary
from .resources import WindowsProcess


def execute(job, output):
    write_json(output / "_worker_pid.tmp", dict(pid=os.getpid()))
    (output / "_worker_pid.tmp").replace(output / "_worker_pid.json")
    process = WindowsProcess()
    recorder = Recorder(output, process)
    result = dict(complete=False, error="WORKER_FAILURE", mode=job["mode"])
    owner = None
    try:
        if (
            job["mode"] not in {"synthetic", "baseline", "profile", "targeted"}
            or type(job["detailed"]) is not bool
            or (job.get("unwrapped") and job["mode"] != "synthetic")
        ):
            raise ValueError("INVALID_PRIVATE_JOB")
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
            if synthetic:
                from .synthetic import SyntheticEngine, evidence, run

                fixture = SyntheticEngine()
                manifest = evidence(output)
                engine = fixture if job.get("unwrapped") else Engine(fixture, recorder)
            else:
                from nfl_quant.core.players.remediation.discovery import discover

                from .artifacts import archive, provenance
                from .catalog import MANIFEST, REPORTS

                # Recheck source and archive in this fresh worker before engine construction.
                provenance(job["repo"])
                custody = archive(job["archive"])
                manifest = Path(job["archive"]) / MANIFEST
                with recorder.stage("S04"):
                    owner, engine = live_engine(recorder)
            with (
                nullcontext()
                if job.get("unwrapped")
                else instrument(recorder, enabled=job["detailed"])
            ):
                with recorder.stage("DISCOVERY"):
                    if synthetic:
                        report = run(engine, manifest)
                    else:
                        report = discover(
                            engine,
                            source_id=custody["source_id"],
                            selections=custody["selections"],
                            candidate_ids=custody["candidate_filter"],
                            evidence_manifest=manifest,
                        )
            # Accepted discovery has closed its connection before validation/output.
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
            result = dict(
                complete=True,
                error=None,
                mode=job["mode"],
                semantic_match=comparison["semantic_match"],
                protections=engine.verifications
                if isinstance(engine, Engine)
                else "synthetic accepted calls only",
                synthetic=synthetic,
                accepted_discovery_called=True,
            )
    except BaseException:
        # Never serialize arbitrary exception messages/types/SQL/parameters/tracebacks.
        result = dict(complete=False, error="WORKER_FAILURE", mode=job["mode"])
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
        result["last_worker_native_counters"] = process.sample()
        result["peak_scope"] = (
            "Native process lifetime peak through final worker checkpoint; not stage allocations."
        )
        write_json(output / "worker_result.json", result)
        process.close()
    return 0 if result["complete"] else 1


def main():
    # Only a private job file from the parent is accepted, never executable operator code.
    path = Path(sys.argv[1]).resolve(strict=True)
    return execute(read_json(path), path.parent)


if __name__ == "__main__":
    raise SystemExit(main())
