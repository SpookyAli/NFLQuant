"""Contained worker: barrier and exact arm binding precede workload/engine access."""

import json
import sys
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from nfl_quant.diagnostics.remediation_profiling.artifacts import (
    diagnostic_digest,
    semantic_compare,
    write_json,
)
from nfl_quant.diagnostics.remediation_profiling.lifecycle import await_start, cancelled
from nfl_quant.diagnostics.remediation_profiling.metrics import Recorder, batch_summary
from nfl_quant.diagnostics.remediation_profiling.resources import WindowsProcess
from nfl_quant.diagnostics.remediation_profiling.safety import no_database

from .bindings import import_origins, validate
from .contracts import ContractError, ordinal, require
from .contracts import load_json as read_json


def execute(job, output, binding):
    recorder = Recorder(output)
    engine = owner = process = None
    fingerprints, report, initial, final, origins = {}, None, None, None, {}
    result = dict(
        measurement_completed=False,
        error="INCOMPLETE",
        input_custody_status="UNVERIFIED",
        semantic_comparison_status="NOT_AVAILABLE",
    )
    try:
        await_start(job, output, binding)
        manifest = read_json(job["manifest_path"])
        require(
            diagnostic_digest(manifest) == job["input_binding"]["manifest_digest"],
            "MANIFEST_CHANGED",
        )
        ordinal(job["arm"], job["ordinal"])
        initial = validate(manifest)
        require(job["settings_root"] == manifest["settings_root"], "WORKER_SETTINGS_ROOT_CHANGED")
        require(
            job["purpose"] == manifest["purpose"] and job["mode"] == manifest["mode"],
            "WORKER_MODE_MISMATCH",
        )
        from . import campaign
        from .authority import authorization

        registered = campaign.active(job["campaign_root"], job["attempt"], manifest)
        public_authorization = authorization(
            manifest,
            job["authorization"],
            registered,
            job["attempt"]["attempt_id"],
            job["arm"],
            job["ordinal"],
        )
        require(
            public_authorization == job["attempt"]["authorization"]
            and job["input_binding"]["campaign_digest"] == job["attempt"]["campaign_digest"]
            and job["input_binding"]["attempt_digest"] == diagnostic_digest(job["attempt"]),
            "WORKER_ATTEMPT_BINDING_CHANGED",
        )
        with no_database():
            require(
                initial == job["input_binding"]["manifest_digest"]
                and job["repo"] == manifest["arms"][job["arm"]]["root"],
                "WORKER_BINDING_CHANGED",
            )
            import_origins(manifest, job["arm"])
        process = WindowsProcess()
        recorder.process = process
        from nfl_quant.core.players.remediation.discovery import discover
        from nfl_quant.diagnostics.remediation_profiling.catalog import MANIFEST, REPORTS

        from .instrumentation import instrument
        from .proxy import Engine

        cancelled(output)
        synthetic = manifest["purpose"] == "synthetic"
        from nfl_quant.core.players.identity import PlayerStore

        from .proxy import stop

        def no_player_store(*args, **kwargs):
            stop("PLAYER_STORE_FORBIDDEN")

        with (
            no_database() if synthetic else nullcontext(),
            patch.object(PlayerStore, "__init__", no_player_store),
        ):
            if synthetic:
                from nfl_quant.diagnostics.remediation_profiling.synthetic import evidence

                from .synthetic import Engine as Fixture

                fixture = Fixture(
                    **dict(
                        count=manifest["synthetic_fixture"]["depth_rows"],
                        espn=manifest["synthetic_fixture"]["espn"],
                    )
                )
                fixture_dir = output / "_fixture"
                fixture_dir.mkdir()
                evidence_manifest = evidence(fixture_dir)
                raw = fixture
            else:
                from nfl_quant.diagnostics.remediation_profiling.sql import live_engine

                cancelled(output)
                owner, protected = live_engine(recorder)
                raw = protected.value
                evidence_manifest = Path(manifest["archives"]["historical_root"]) / MANIFEST
            engine = Engine(raw, recorder, job["arm"], manifest["scope"]["source_id"])
            with instrument(recorder, engine, detailed=manifest["mode"] == "detailed") as observed:
                with recorder.stage("DISCOVERY"):
                    cancelled(output)
                    report = discover(
                        engine,
                        source_id=manifest["scope"]["source_id"],
                        selections=manifest["scope"]["selections"],
                        candidate_ids=manifest["scope"]["candidate_filter"],
                        evidence_manifest=evidence_manifest,
                    )
                fingerprints = dict(observed)
            reference = (
                report
                if synthetic
                else read_json(Path(manifest["archives"]["historical_root"]) / REPORTS[0])
            )
            comparison = semantic_compare(report, reference)
            write_json(output / "discovery_report.json", report)
            write_json(output / "semantic_comparison.json", comparison)
            write_json(
                output / "semantic_receipt.json",
                dict(
                    fingerprints=fingerprints,
                    source_id=report["source_id"],
                    selections=report["selections"],
                    candidate_filter=report["candidate_filter"],
                    discovery_fingerprint=report["discovery_fingerprint"],
                    counts=report["counts"],
                    safety=report["safety"],
                    coverage_fingerprint=report["dependency_fingerprint"],
                ),
            )
            result.update(
                measurement_completed=True,
                error=None,
                semantic_comparison_status="MATCH"
                if comparison["semantic_match"]
                else "REVIEW_REQUIRED",
            )
    except ContractError:
        result.update(error="CUSTODY_FAILURE", input_custody_status="FAILED")
    except BaseException:
        result["error"] = "WORKLOAD_OR_RETRIEVAL_FAILURE"
    finally:
        if owner is not None:
            owner.dispose()
        recorder.close_batch()
        try:
            with no_database():
                final = validate(manifest)
                require(final == initial, "FINAL_CUSTODY_CHANGED")
                origins = import_origins(manifest, job["arm"])
            if result["input_custody_status"] != "FAILED":
                result["input_custody_status"] = "VERIFIED" if initial is not None else "UNVERIFIED"
        except BaseException:
            result.update(error="CUSTODY_FAILURE", input_custody_status="FAILED")
        write_json(output / "custody_initial.json", dict(manifest_digest=initial))
        write_json(output / "custody_final.json", dict(manifest_digest=final, origins=origins))
        write_json(output / "stage_metrics.json", recorder.stage_report())
        write_json(output / "pbp_batch_metrics.json", batch_summary(recorder))
        write_json(output / "sql_summary.json", dict(queries=dict(recorder.sql)))
        write_json(
            output / "depth_metrics.json",
            engine.depth_report()
            if engine is not None
            else dict(queries=[], acquisition_seconds=None),
        )
        result.update(
            last_worker_native_counters=process.sample() if process else None,
            input_binding=job["input_binding"],
            protections=engine.verifications if engine else [],
            arm=job["arm"],
            ordinal=job["ordinal"],
            mode=job["mode"],
            purpose=job["purpose"],
        )
        write_json(output / "worker_result.json", result)
        if process:
            process.close()
    return 0 if result["measurement_completed"] and result["error"] is None else 1


def main():
    path = Path(sys.argv[1]).resolve(strict=True)
    data = path.read_bytes()
    return execute(json.loads(data), path.parent, sha256(data).hexdigest())


if __name__ == "__main__":
    raise SystemExit(main())
