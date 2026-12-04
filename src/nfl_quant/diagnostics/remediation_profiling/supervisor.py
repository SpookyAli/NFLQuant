"""One fresh worker, sampled budgets, cooperative stop then verified termination."""

import os
import subprocess
import sys
import time
from pathlib import Path

from .artifacts import DiagnosticError, read_json, write_json
from .resources import WindowsProcess


def stop(process, output, *, grace_seconds=0.5, worker_counter=None):
    (output / "_cancel").touch(exist_ok=True)
    try:
        process.wait(timeout=grace_seconds)
    except subprocess.TimeoutExpired:
        discovered = None
        if worker_counter is None or worker_counter.pid == process.pid:
            pid_path = output / "_worker_pid.json"
            if pid_path.exists():
                pid = read_json(pid_path)["pid"]
                if worker_counter is None or worker_counter.pid != pid:
                    discovered = WindowsProcess(pid)
                    worker_counter = discovered
        if worker_counter is not None and worker_counter.pid != process.pid:
            worker_counter.terminate()
        if discovered is not None:
            discovered.close()
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    if process.poll() is None:
        raise DiagnosticError("WORKER_TERMINATION_UNVERIFIED")
    if worker_counter is not None and not worker_counter.terminated():
        worker_counter.terminate()


def monitor(
    process,
    output,
    limits,
    *,
    counter_factory=WindowsProcess,
    clock=time.perf_counter,
    pause=time.sleep,
):
    started = clock()
    samples, reason, last_active = [], None, []
    counters = None
    worker_pid, final_native, worker_terminated = None, None, False

    def attach_worker():
        nonlocal worker_pid, counters
        if worker_pid is None and (output / "_worker_pid.json").exists():
            worker_pid = read_json(output / "_worker_pid.json")["pid"]
            if type(worker_pid) is not int or worker_pid < 1:
                raise DiagnosticError("INVALID_WORKER_PID")
            if worker_pid != process.pid:
                counters.close()
                counters = counter_factory(worker_pid)

    try:
        counters = counter_factory(process.pid)
        attach_worker()
        while process.poll() is None:
            attach_worker()
            sample = counters.sample()
            elapsed = clock() - started
            try:
                heartbeat = read_json(output / "_heartbeat.json")
                last_active = heartbeat["active"]
            except OSError, ValueError, KeyError:
                pass  # Atomic first heartbeat may not yet exist; never affects guard checks.
            samples.append(
                dict(
                    elapsed_seconds=elapsed, active=last_active, counter_pid=counters.pid, **sample
                )
            )
            reason = limits.violation(elapsed, sample)
            if reason:
                stop(process, output, worker_counter=counters)
                break
            pause(limits.sample_ms / 1000)
    except BaseException:
        reason = "MONITOR_FAILURE"
        if process.poll() is None:
            stop(process, output, worker_counter=counters)
    finally:
        if counters is not None:
            try:
                attach_worker()
                worker_terminated = worker_pid is not None and counters.terminated()
                if not worker_terminated:
                    reason = reason or (
                        "WORKER_FAILURE" if process.returncode else "WORKER_TERMINATION_UNVERIFIED"
                    )
                    stop(process, output, worker_counter=counters)
                    worker_terminated = worker_pid is not None and counters.terminated()
                final_native = counters.sample()
            except Exception:
                reason = reason or "FINAL_COUNTER_VERIFICATION_FAILED"
            counters.close()
    elapsed = clock() - started
    if reason is None and elapsed >= limits.wall_seconds:
        reason = "WALL_BUDGET"
    terminated = process.poll() is not None
    try:
        worker = read_json(output / "worker_result.json")
    except OSError, ValueError:
        worker = {}
    complete = (
        terminated
        and worker_terminated
        and process.returncode == 0
        and worker.get("complete") is True
        and reason is None
    )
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
                "Sampled active stages; short stages can have NO sample. "
                "Native lifetime peak is separate. No allocation inference."
            ),
        ),
    )
    summary = dict(
        complete=complete,
        stop_reason=reason or (None if complete else "WORKER_FAILURE"),
        worker_termination_verified=terminated and worker_terminated,
        worker_exit_code=process.returncode,
        worker_pid=worker_pid,
        final_native_counters=final_native,
        final_native_scope="Post-exit native process counters if supported; otherwise null.",
        spawn_to_exit_wall_seconds=elapsed,
        sampled_max_working_set_bytes=max((s["working_set_bytes"] for s in samples), default=None),
        last_sampled_lifetime_peak_working_set_bytes=samples[-1]["lifetime_peak_working_set_bytes"]
        if samples
        else None,
        worker=worker,
        retry_performed=False,
    )
    # Final validity is the parent decision, including post-worker sampling/exit guard checks.
    write_json(output / "measurement_status.json", summary)
    return summary


def spawn(job, output, limits):
    output = Path(output)
    output.mkdir(exist_ok=False)
    job_path = output / "_job.json"
    write_json(job_path, job)
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(job["repo"]) / "src")
    started = time.perf_counter()
    process = subprocess.Popen(
        [sys.executable, "-m", "nfl_quant.diagnostics.remediation_profiling.worker", str(job_path)],
        cwd=job["settings_root"],
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    result = monitor(process, output, limits)
    result["parent_total_wall_seconds"] = time.perf_counter() - started
    return result
