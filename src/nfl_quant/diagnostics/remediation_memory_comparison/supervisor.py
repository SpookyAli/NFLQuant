"""Fixed comparative worker dispatch, reusing unchanged containment/monitor primitives."""

import os
import sys
import time
from pathlib import Path
from uuid import uuid4

from nfl_quant.diagnostics.remediation_profiling.artifacts import checksum, write_json
from nfl_quant.diagnostics.remediation_profiling.lifecycle import ContainedProcess, SingleFlight
from nfl_quant.diagnostics.remediation_profiling.resources import (
    Limits,
    ResourceGateFailure,
    WindowsProcess,
)
from nfl_quant.diagnostics.remediation_profiling.supervisor import monitor

from .contracts import require


def spawn(job, output, limits, *, lease=None, started=None):
    invocation_started = time.perf_counter()
    require(isinstance(limits, Limits), "INVALID_RESOURCE_CONFIGURATION")
    if job["purpose"] == "live":
        require(
            isinstance(lease, SingleFlight)
            and lease.handle
            and lease.settings_root == Path(job["settings_root"]).resolve(),
            "LIVE_SINGLE_FLIGHT_REQUIRED",
        )
    from . import campaign
    from .contracts import load_json

    campaign.active(job["campaign_root"], job["attempt"], load_json(job["manifest_path"]))
    require(
        Path(output).resolve() == Path(job["attempt"]["output"]) / "worker",
        "WORKER_OUTPUT_BINDING_CHANGED",
    )
    initial = WindowsProcess()
    try:
        initial_sample = initial.sample()
        available = initial_sample["available_physical_bytes"]
        if available < limits.available_mib * 2**20:
            raise ResourceGateFailure(
                "INITIAL_AVAILABLE_MEMORY_FLOOR",
                ["AVAILABLE_MEMORY_FLOOR"],
                dict(available_physical_bytes=available),
            )
    finally:
        initial.close()
    output = Path(output)
    output.mkdir(exist_ok=False)
    write_json(output / "initial_resources.json", initial_sample)
    job = dict(
        job, token=lease.token if lease else uuid4().hex, startup_seconds=limits.startup_seconds
    )
    write_json(output / "_job.json", job)
    binding = checksum(output / "_job.json")
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(job["repo"]) / "src")
    process = ContainedProcess(
        [
            sys.executable,
            "-m",
            "nfl_quant.diagnostics.remediation_memory_comparison.worker",
            str(output / "_job.json"),
        ],
        cwd=job["settings_root"],
        env=environment,
        token=job["token"],
    )
    try:
        write_json(
            output / "_launcher.json",
            dict(pid=process.pid, job_name=process.job_name, token=job["token"]),
        )
        return monitor(
            process,
            output,
            limits,
            job,
            binding=binding,
            started=started,
            invocation_started=invocation_started,
        )
    finally:
        process.close()
