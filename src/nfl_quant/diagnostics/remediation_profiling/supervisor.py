"""Monitored start and contained shutdown; final gates never erase prior violations."""

import os
import sys
import time
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from .artifacts import DiagnosticError, checksum, read_json, write_json
from .completion import outcome, reconcile
from .lifecycle import ContainedProcess, SingleFlight
from .resources import Limits, ResourceGateFailure, WindowsProcess


def monitor(
    process,
    output,
    limits,
    job,
    *,
    binding,
    counter_factory=WindowsProcess,
    clock=time.perf_counter,
    pause=time.sleep,
    started=None,
    invocation_started=None,
):
    invocation_started = clock() if invocation_started is None else invocation_started
    started = invocation_started if started is None else started
    startup_deadline = min(started + limits.wall_seconds, clock() + limits.startup_seconds)
    counters, worker_pid, released, reason = None, None, False, None
    observations, samples, violations = {}, [], []
    tree_terminated, worker_terminated = False, False
    last_active = []
    try:
        while True:
            elapsed = clock() - started
            if elapsed >= limits.wall_seconds:
                reason = "WALL_BUDGET"
                violations.append(reason)
                break
            if not released and clock() >= startup_deadline:
                reason = "STARTUP_TIMEOUT"
                break
            if (output / "_cancel").exists():
                reason = "CANCELLED"
                break
            if worker_pid is None and (output / "_worker_pid.json").exists():
                handshake = read_json(output / "_worker_pid.json")
                worker_pid = handshake["pid"]
                if (
                    type(worker_pid) is not int
                    or worker_pid < 1
                    or handshake != dict(pid=worker_pid, token=job["token"], job_sha256=binding)
                ):
                    raise DiagnosticError("INVALID_WORKER_HANDSHAKE")
                counters = counter_factory(worker_pid)
                if not process.contains(counters.handle):
                    raise DiagnosticError("WORKER_NOT_CONTAINED")
            launcher_exit = process.poll()
            if launcher_exit is not None:
                if launcher_exit != 0:
                    reason = "WORKER_EXIT_NONZERO"
                elif not released:
                    reason = "LAUNCHER_EXIT_BEFORE_START"
                (output / "_cancel").touch(exist_ok=True)
                native_done = counters.wait_terminated(0.5) if counters else False
                drained = process.wait_empty(0.5)
                if not native_done or not drained:
                    reason = reason or "LAUNCHER_EXIT_BEFORE_WORKER_TERMINATION"
                break
            if counters is not None:
                sample = counters.sample()
                elapsed = clock() - started
                observations["last_parent"] = sample
                extrema = observations.setdefault("parent_extrema", dict(sample))
                for key in sample:
                    extrema[key] = (
                        min(extrema[key], sample[key])
                        if key == "available_physical_bytes"
                        else max(extrema[key], sample[key])
                    )
                try:
                    last_active = read_json(output / "_heartbeat.json")["active"]
                except OSError, ValueError, KeyError:
                    pass
                samples.append(
                    dict(
                        elapsed_seconds=elapsed,
                        active=last_active,
                        counter_pid=worker_pid,
                        **sample,
                    )
                )
                observed_violations = limits.violations(elapsed, sample)
                if observed_violations:
                    violations.extend(observed_violations)
                    reason = observed_violations[0]
                    break
                if not released:
                    if checksum(output / "_job.json") != binding:
                        raise DiagnosticError("JOB_BINDING_CHANGED")
                    if clock() >= startup_deadline:
                        reason = "STARTUP_TIMEOUT"
                        break
                    write_json(
                        output / "_start.tmp",
                        dict(pid=worker_pid, token=job["token"], job_sha256=binding),
                    )
                    (output / "_start.tmp").replace(output / "_start.json")
                    released = True
            pause(limits.sample_ms / 1000)
    except BaseException:
        reason = reason or "MONITOR_FAILURE"
    finally:
        try:
            tree_terminated = process.stop(output) if reason else process.wait_empty(0.5)
            if not tree_terminated:
                reason = reason or "CONTAINMENT_TERMINATION_UNVERIFIED"
                tree_terminated = process.stop(output)
            worker_terminated = tree_terminated and (
                counters.wait_terminated() if counters else True
            )
            if not worker_terminated:
                reason = reason or "WORKER_TERMINATION_UNVERIFIED"
        except BaseException:
            reason = reason or "WORKER_TERMINATION_UNVERIFIED"
        if counters is not None:
            try:
                observations["post_exit"] = counters.sample()
            except Exception:
                observations["post_exit"] = None
            counters.close()
    try:
        worker = read_json(output / "worker_result.json")
    except OSError, ValueError:
        worker = {}
    observations["worker_final"] = worker.get("last_worker_native_counters")
    observations.setdefault("post_exit", None)
    peaks = {}
    for sample in samples:
        for name in sample["active"]:
            peaks[name] = max(peaks.get(name, 0), sample["working_set_bytes"])
    write_json(
        output / "memory_samples.json",
        dict(
            samples=samples,
            stage_sampled_max_working_set_bytes=peaks,
            interpretation=(
                "Latest heartbeat attribution; sampled stages, not allocations. "
                "Native lifetime peak is separate."
            ),
        ),
    )
    resources = reconcile(limits, clock() - started, observations, violations)
    custody = worker.get("input_custody_status", "UNVERIFIED")
    measurement = worker.get("measurement_completed") is True
    monitoring_verified = released and (reason is None or reason in violations)
    summary = outcome(
        measurement_completed=measurement,
        termination_verified=worker_terminated,
        resources=resources["status"],
        custody=custody,
        semantic=worker.get("semantic_comparison_status", "NOT_AVAILABLE"),
        monitoring_verified=monitoring_verified,
    )
    summary.update(
        stop_reason=reason or worker.get("error"),
        launcher_pid=process.pid,
        worker_pid=worker_pid,
        worker_identity_verified=worker_pid is not None and counters is not None,
        startup_barrier_released=released,
        process_tree_termination_verified=tree_terminated,
        termination_verification_basis=(
            "job_empty_and_native_handle"
            if worker_terminated and counters
            else "job_empty_only"
            if tree_terminated
            else "UNVERIFIED"
        ),
        launcher_exit_code=process.poll(),
        observations=observations,
        resource_reconciliation=resources,
        input_binding=job["input_binding"],
        worker=worker,
        parent_total_wall_seconds=clock() - invocation_started,
        limits=asdict(limits),
        retry_performed=False,
    )
    write_json(output / "measurement_status.json", summary)
    return summary


def spawn(job, output, limits, *, lease=None, started=None, process_factory=ContainedProcess):
    invocation_started = time.perf_counter()
    if not isinstance(limits, Limits):
        raise DiagnosticError("INVALID_RESOURCE_CONFIGURATION")
    if job["mode"] != "synthetic":
        if (
            not isinstance(lease, SingleFlight)
            or not lease.handle
            or lease.settings_root != Path(job["settings_root"]).resolve()
        ):
            raise DiagnosticError("LIVE_SINGLE_FLIGHT_REQUIRED")
    initial = WindowsProcess()
    try:
        available = initial.sample()["available_physical_bytes"]
        if available < limits.available_mib * 1024**2:
            raise ResourceGateFailure(
                "INITIAL_AVAILABLE_MEMORY_FLOOR",
                ["AVAILABLE_MEMORY_FLOOR"],
                dict(available_physical_bytes=available),
            )
    finally:
        initial.close()
    output = Path(output)
    output.mkdir(exist_ok=False)
    job = dict(
        job, token=lease.token if lease else uuid4().hex, startup_seconds=limits.startup_seconds
    )
    write_json(output / "_job.json", job)
    binding = checksum(output / "_job.json")
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(job["repo"]) / "src")
    process = process_factory(
        [
            sys.executable,
            "-m",
            "nfl_quant.diagnostics.remediation_profiling.worker",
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
