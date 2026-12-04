"""Deterministic synthetic worker failures/guards, including private-memory stops."""

import subprocess
from types import SimpleNamespace

import pytest

from nfl_quant.diagnostics.remediation_profiling.artifacts import read_json, write_json
from nfl_quant.diagnostics.remediation_profiling.resources import Limits
from nfl_quant.diagnostics.remediation_profiling.supervisor import monitor


class Process:
    pid = 123

    def __init__(self, status=None):
        self.returncode = status
        self.terminations = 0

    def poll(self):
        return self.returncode

    def wait(self, timeout):
        if self.returncode is None:
            raise subprocess.TimeoutExpired("synthetic", timeout)
        return self.returncode

    def terminate(self):
        self.terminations += 1
        self.returncode = 1

    def kill(self):
        self.returncode = 9


class Counter:
    def __init__(self, pid, **overrides):
        self.pid, self.overrides = pid, overrides

    def sample(self):
        return dict(
            working_set_bytes=100,
            private_bytes=200,
            lifetime_peak_working_set_bytes=999,
            available_physical_bytes=2**30,
            process_cpu_seconds=1,
            **self.overrides,
        )

    def close(self):
        pass

    def terminated(self):
        return True


@pytest.mark.parametrize(
    "reason,field,value",
    [
        ("WALL_BUDGET", None, None),
        ("PROCESS_MEMORY_BUDGET", "working_set_bytes", 2**20),
        ("PROCESS_MEMORY_BUDGET", "private_bytes", 2**20),
        ("AVAILABLE_MEMORY_FLOOR", "available_physical_bytes", 0),
    ],
)
def test_budget_stops_are_incomplete_and_termination_is_verified(tmp_path, reason, field, value):
    process, clock = Process(), SimpleNamespace(value=0)
    write_json(tmp_path / "_worker_pid.json", dict(pid=123))

    def sample():
        return dict(Counter(123).sample(), **({field: value} if field else {}))

    def advance(seconds):
        clock.value += 1

    summary = monitor(
        process,
        tmp_path,
        Limits(1, 1, 1, 10),
        counter_factory=lambda pid: SimpleNamespace(
            pid=pid,
            sample=sample,
            close=lambda: None,
            terminated=lambda: process.returncode is not None,
        ),
        clock=lambda: clock.value,
        pause=advance,
    )
    assert summary["complete"] is False
    assert summary["stop_reason"] == reason
    assert summary["worker_termination_verified"] is True
    assert process.terminations == 1 and (tmp_path / "_cancel").exists()
    assert summary["retry_performed"] is False
    assert read_json(tmp_path / "measurement_status.json")["complete"] is False


def test_worker_failure_never_becomes_success(tmp_path):
    result = monitor(Process(1), tmp_path, Limits(10, 1, 1, 10), counter_factory=Counter)
    assert result["complete"] is False and result["stop_reason"] == "WORKER_FAILURE"


def test_partial_worker_result_is_incomplete(tmp_path):
    (tmp_path / "worker_result.json").write_text('{"complete":')
    result = monitor(Process(0), tmp_path, Limits(10, 1, 1, 10), counter_factory=Counter)
    assert result["complete"] is False


def test_monitor_failure_is_fatal_and_secret_safe(tmp_path):
    process = Process()

    def fail():
        raise RuntimeError("SECRET postgres://credentials")

    result = monitor(
        process,
        tmp_path,
        Limits(10, 1, 1, 10),
        counter_factory=lambda pid: SimpleNamespace(
            pid=pid,
            sample=fail,
            close=lambda: None,
            terminated=lambda: process.returncode is not None,
        ),
    )
    assert result["stop_reason"] == "MONITOR_FAILURE" and result["complete"] is False
    assert "SECRET" not in (tmp_path / "measurement_status.json").read_text()


def test_monitor_uses_actual_worker_pid_and_sampled_stage_peaks(tmp_path):
    process = Process()
    write_json(tmp_path / "_worker_pid.json", dict(pid=456))
    write_json(tmp_path / "_heartbeat.json", dict(active=["DISCOVERY", "S19"]))
    write_json(tmp_path / "worker_result.json", dict(complete=True))
    opened = []

    def factory(pid):
        opened.append(pid)
        return Counter(pid)

    def finished(seconds):
        process.returncode = 0

    result = monitor(
        process, tmp_path, Limits(10, 1, 1, 10), counter_factory=factory, pause=finished
    )
    assert opened == [123, 456] and result["worker_pid"] == 456
    assert result["complete"] is True
    memory = read_json(tmp_path / "memory_samples.json")
    assert memory["stage_sampled_max_working_set_bytes"] == dict(DISCOVERY=100, S19=100)
    assert result["final_native_counters"]["lifetime_peak_working_set_bytes"] == 999


def test_launcher_exit_does_not_prove_actual_worker_termination(tmp_path):
    process = Process(0)
    write_json(tmp_path / "_worker_pid.json", dict(pid=456))
    write_json(tmp_path / "worker_result.json", dict(complete=True))
    worker = Counter(456)
    state = dict(terminated=False, kills=0)
    worker.terminated = lambda: state["terminated"]

    def terminate():
        state.update(terminated=True, kills=state["kills"] + 1)

    worker.terminate = terminate
    result = monitor(
        process,
        tmp_path,
        Limits(10, 1, 1, 10),
        counter_factory=lambda pid: worker if pid == 456 else Counter(pid),
    )
    assert state == dict(terminated=True, kills=1)
    assert result["complete"] is False
    assert result["worker_termination_verified"] is True
    assert result["stop_reason"] == "WORKER_TERMINATION_UNVERIFIED"
