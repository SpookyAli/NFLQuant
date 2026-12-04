"""Real Windows descendants, barriers and local exclusion; sockets/DB are never used."""

import os
import sys
import time
from pathlib import Path
from uuid import uuid4

import pytest

from nfl_quant.diagnostics.remediation_profiling.artifacts import (
    DiagnosticError,
    checksum,
    write_json,
)
from nfl_quant.diagnostics.remediation_profiling.lifecycle import ContainedProcess, SingleFlight
from nfl_quant.diagnostics.remediation_profiling.resources import Limits, WindowsProcess
from nfl_quant.diagnostics.remediation_profiling.supervisor import monitor, spawn

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Native Windows containment")
HELPER = Path(__file__).with_name("helper_lifecycle.py")
REPO = Path(__file__).resolve().parents[3]


def launch(path, mode):
    job = dict(
        token=uuid4().hex, startup_seconds=5, input_binding={"probe": True}, settings_root=str(path)
    )
    write_json(path / "_job.json", job)
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(REPO / "src")
    process = ContainedProcess(
        [sys.executable, str(HELPER), str(path / "_job.json"), mode],
        cwd=REPO,
        env=environment,
        token=job["token"],
    )
    return job, process


def wait_file(path):
    deadline = time.perf_counter() + 5
    while not path.exists() and time.perf_counter() < deadline:
        time.sleep(0.01)
    assert path.exists()


@pytest.mark.parametrize("mode", ["normal", "delayed", "missing", "orphan", "orphan-no-handshake"])
def test_actual_windows_lifecycle(tmp_path, mode):
    job, process = launch(tmp_path, mode)
    try:
        result = monitor(
            process,
            tmp_path,
            Limits(8, 2048, 64, 10, startup_seconds=0.6 if mode == "missing" else 2),
            job,
            binding=checksum(tmp_path / "_job.json"),
        )
        assert result["worker_termination_verified"] and process.empty()
        if mode in {"normal", "delayed"}:
            assert result["startup_barrier_released"] and (tmp_path / "_passed_start.json").exists()
            assert result["monitoring_status"] == "VERIFIED", {
                key: result[key]
                for key in (
                    "stop_reason",
                    "launcher_exit_code",
                    "worker_termination_verified",
                    "startup_barrier_released",
                )
            }
        else:
            assert result["stop_reason"] == (
                "STARTUP_TIMEOUT"
                if mode == "missing"
                else "LAUNCHER_EXIT_BEFORE_START"
                if mode == "orphan-no-handshake"
                else "LAUNCHER_EXIT_BEFORE_WORKER_TERMINATION"
            )
        assert result["complete"] is False  # lifecycle probe is not a discovery measurement
    finally:
        process.close()


def test_actual_worker_cannot_pass_unreleased_barrier(tmp_path):
    job, process = launch(tmp_path, "normal")
    try:
        wait_file(tmp_path / "_worker_pid.json")
        time.sleep(0.1)
        assert not (tmp_path / "_passed_start.json").exists()
        assert process.stop(tmp_path) and process.empty()
        assert not (tmp_path / "_passed_start.json").exists()
    finally:
        process.close()


def test_closing_last_job_handle_kills_blocked_actual_worker(tmp_path):
    job, process = launch(tmp_path, "normal")
    native = None
    try:
        wait_file(tmp_path / "_worker_pid.json")
        from nfl_quant.diagnostics.remediation_profiling.artifacts import read_json

        native = WindowsProcess(read_json(tmp_path / "_worker_pid.json")["pid"])
        assert process.contains(native.handle)
        process.close()
        assert native.wait_terminated()
        assert not (tmp_path / "_passed_start.json").exists()
    finally:
        if native:
            native.close()
        process.close()


def test_native_initial_memory_violation_prevents_start(tmp_path):
    job, process = launch(tmp_path, "normal")
    try:
        result = monitor(
            process, tmp_path, Limits(5, 1, 64, 10), job, binding=checksum(tmp_path / "_job.json")
        )
        assert not result["startup_barrier_released"]
        assert result["resource_reconciliation_status"] == "VIOLATED"
        assert process.empty() and not (tmp_path / "_passed_start.json").exists()
    finally:
        process.close()


def test_native_handle_failure_contains_and_stops_worker(tmp_path):
    job, process = launch(tmp_path, "normal")

    def failure(pid):
        raise OSError("synthetic handle acquisition failure")

    try:
        result = monitor(
            process,
            tmp_path,
            Limits(5, 2048, 64, 10),
            job,
            binding=checksum(tmp_path / "_job.json"),
            counter_factory=failure,
        )
        assert not result["startup_barrier_released"] and result["worker_termination_verified"]
        assert result["stop_reason"] == "MONITOR_FAILURE" and process.empty()
        assert not (tmp_path / "_passed_start.json").exists()
    finally:
        process.close()


def test_actual_parent_monitor_failure_stops_all_descendants(tmp_path):
    job, process = launch(tmp_path, "hold")

    def counter(pid):
        native = WindowsProcess(pid)
        sample = native.sample
        calls = 0

        def intermittent():
            nonlocal calls
            calls += 1
            if calls > 1:
                raise OSError("synthetic monitor failure")
            return sample()

        native.sample = intermittent
        return native

    try:
        result = monitor(
            process,
            tmp_path,
            Limits(5, 2048, 64, 10),
            job,
            binding=checksum(tmp_path / "_job.json"),
            counter_factory=counter,
        )
        assert result["stop_reason"] == "MONITOR_FAILURE"
        assert result["worker_termination_verified"] and process.empty()
        assert not result["complete"]
    finally:
        process.close()


def test_initial_system_floor_checked_before_process_creation(tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("worker must not be created")

    with pytest.raises(DiagnosticError, match="INITIAL_AVAILABLE_MEMORY_FLOOR"):
        spawn(
            dict(mode="synthetic"),
            tmp_path / "never-created",
            Limits(5, 2048, 2**30, 10),
            process_factory=forbidden,
        )
    assert not (tmp_path / "never-created").exists()


def test_independent_live_supervisor_rejected_by_local_single_flight(tmp_path):
    job, process = launch(tmp_path, "lock")
    try:
        wait_file(tmp_path / "_lock_ready.json")
        with pytest.raises(DiagnosticError, match="LIVE_SINGLE_FLIGHT_BLOCKED"):
            SingleFlight(tmp_path, uuid4().hex)
        assert process.stop(tmp_path) and process.empty()
        lease = SingleFlight(tmp_path, uuid4().hex)
        lease.close(verified_cleanup=True)
    finally:
        process.close()


def test_unknown_or_interrupted_owner_is_not_deleted(tmp_path):
    lease = SingleFlight(tmp_path, uuid4().hex)
    lease.close(verified_cleanup=False)
    before = lease.path.read_bytes()
    with pytest.raises(DiagnosticError, match="LIVE_SINGLE_FLIGHT_BLOCKED"):
        SingleFlight(tmp_path, uuid4().hex)
    assert lease.path.read_bytes() == before
