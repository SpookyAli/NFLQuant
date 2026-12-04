"""Deterministic lifecycle/resource failures through the monitored-start protocol."""

from types import SimpleNamespace

import pytest

from nfl_quant.diagnostics.remediation_profiling.artifacts import checksum, read_json, write_json
from nfl_quant.diagnostics.remediation_profiling.resources import Limits
from nfl_quant.diagnostics.remediation_profiling.supervisor import monitor


def sample(**changes):
    return dict(
        dict(
            working_set_bytes=100,
            private_bytes=200,
            lifetime_peak_working_set_bytes=999,
            available_physical_bytes=2**30,
            process_cpu_seconds=1,
        ),
        **changes,
    )


class Process:
    pid = 123

    def __init__(self):
        self.returncode, self.finished, self.stops = None, False, 0

    def poll(self):
        return self.returncode

    def empty(self):
        return self.finished

    def wait_empty(self, timeout_seconds=0.5):
        return self.finished

    def contains(self, handle):
        return handle == 456

    def stop(self, output):
        self.stops += 1
        (output / "_cancel").touch()
        self.finished = True
        self.returncode = 1 if self.returncode is None else self.returncode
        return True


class Counter:
    def __init__(self, process, values=None):
        self.pid, self.handle, self.process = 456, 456, process
        self.values, self.calls = values or [sample()], 0

    def sample(self):
        result = self.values[min(self.calls, len(self.values) - 1)]
        self.calls += 1
        if isinstance(result, Exception):
            raise result
        return result

    def terminated(self):
        return self.process.finished

    def wait_terminated(self, timeout_seconds=5):
        return self.process.finished

    def close(self):
        pass


def prepared(path, *, values=None, handshake=True):
    process = Process()
    counter = Counter(process, values)
    clock = SimpleNamespace(value=0)
    job = dict(token="synthetic-token", input_binding={"synthetic": True})
    write_json(path / "_job.json", job)
    binding = checksum(path / "_job.json")
    hello = dict(pid=456, token=job["token"], job_sha256=binding)
    if handshake:
        write_json(path / "_worker_pid.json", hello)
    worker = dict(
        measurement_completed=True,
        error=None,
        input_custody_status="VERIFIED",
        semantic_comparison_status="MATCH",
        last_worker_native_counters=sample(),
    )

    def finish(seconds):
        clock.value += 0.1
        write_json(path / "worker_result.json", worker)
        process.finished, process.returncode = True, 0

    def run(**kwargs):
        return monitor(
            process,
            path,
            kwargs.pop("limits", Limits(10, 1, 1, 10)),
            job,
            binding=binding,
            counter_factory=kwargs.pop("counter_factory", lambda pid: counter),
            clock=lambda: clock.value,
            pause=kwargs.pop("pause", finish),
            **kwargs,
        )

    return SimpleNamespace(
        process=process,
        counter=counter,
        clock=clock,
        hello=hello,
        worker=worker,
        run=run,
        finish=finish,
    )


@pytest.mark.parametrize(
    "reason,field,value",
    [
        ("WALL_BUDGET", None, None),
        ("PROCESS_MEMORY_BUDGET", "working_set_bytes", 2**20),
        ("PROCESS_MEMORY_BUDGET", "private_bytes", 2**20),
        ("AVAILABLE_MEMORY_FLOOR", "available_physical_bytes", 0),
        ("NATIVE_PEAK_MEMORY_BUDGET", "lifetime_peak_working_set_bytes", 2**20),
    ],
)
def test_budget_stops_are_incomplete_and_termination_is_verified(tmp_path, reason, field, value):
    case = prepared(tmp_path, values=[sample(**({field: value} if field else {})), sample()])
    if field is None:

        def advance(seconds):
            case.clock.value += 1

        result = case.run(limits=Limits(1, 1, 1, 10), pause=advance)
    else:
        result = case.run()
    assert result["complete"] is False
    assert reason in result["resource_reconciliation"]["violations"]
    assert result["worker_termination_verified"] is True
    assert case.process.stops == 1 and (tmp_path / "_cancel").exists()
    assert result["retry_performed"] is False
    assert read_json(tmp_path / "measurement_status.json")["complete"] is False


def test_worker_failure_never_becomes_success(tmp_path):
    case = prepared(tmp_path)

    def failed(seconds):
        case.process.finished, case.process.returncode = True, 1

    result = case.run(pause=failed)
    assert result["complete"] is False and result["measurement_completed"] is False


def test_partial_worker_result_is_incomplete(tmp_path):
    case = prepared(tmp_path)

    def partial(seconds):
        (tmp_path / "worker_result.json").write_text('{"measurement_completed":')
        case.process.finished, case.process.returncode = True, 1

    result = case.run(pause=partial)
    assert result["complete"] is False


def test_nonzero_exit_cannot_be_overridden_by_complete_worker_payload(tmp_path):
    case = prepared(tmp_path)

    def failed_after_report(seconds):
        case.finish(seconds)
        case.process.returncode = 1

    result = case.run(pause=failed_after_report)
    assert result["measurement_completed"] and not result["complete"]
    assert result["stop_reason"] == "WORKER_EXIT_NONZERO"


def test_monitor_failure_is_fatal_and_secret_safe(tmp_path):
    case = prepared(tmp_path, values=[RuntimeError("SECRET postgres://credentials")])
    result = case.run()
    assert result["stop_reason"] == "MONITOR_FAILURE" and result["complete"] is False
    assert "SECRET" not in (tmp_path / "measurement_status.json").read_text()


def test_monitor_uses_actual_worker_pid_and_sampled_stage_peaks(tmp_path):
    case = prepared(tmp_path)
    write_json(tmp_path / "_heartbeat.json", dict(active=["DISCOVERY", "S19"]))
    result = case.run()
    assert result["worker_pid"] == 456 and case.counter.calls == 2
    assert result["complete"] is True and result["startup_barrier_released"] is True
    assert read_json(tmp_path / "_start.json") == case.hello
    memory = read_json(tmp_path / "memory_samples.json")
    assert memory["stage_sampled_max_working_set_bytes"] == dict(DISCOVERY=100, S19=100)
    assert result["resource_reconciliation"]["native_peak_working_set_bytes"] == 999


def test_launcher_exit_does_not_prove_actual_worker_termination(tmp_path):
    case = prepared(tmp_path)
    case.process.returncode = 0
    result = case.run()
    assert case.process.stops == 1 and result["worker_termination_verified"] is True
    assert result["complete"] is False
    assert result["stop_reason"] == "LAUNCHER_EXIT_BEFORE_START"
    assert not (tmp_path / "_start.json").exists()


def test_normal_job_accounting_lag_is_drained_before_completion(tmp_path):
    case = prepared(tmp_path)

    def accounting_lag(seconds):
        case.finish(seconds)
        case.process.finished = False

    def drain(timeout_seconds):
        case.process.finished = True
        return True

    case.process.wait_empty = drain
    case.counter.wait_terminated = lambda *args: True
    result = case.run(pause=accounting_lag)
    assert result["complete"] and result["worker_termination_verified"]
    assert case.process.stops == 0


@pytest.mark.parametrize("delayed", [False, True])
def test_missing_and_delayed_handshake(tmp_path, delayed):
    case = prepared(tmp_path, handshake=False)
    ticks = 0

    def advance(seconds):
        nonlocal ticks
        ticks += 1
        case.clock.value += 0.1
        if delayed and ticks == 1:
            write_json(tmp_path / "_worker_pid.json", case.hello)
        elif delayed:
            case.finish(seconds)

    result = case.run(limits=Limits(10, 1, 1, 10, startup_seconds=0.5), pause=advance)
    assert result["complete"] is delayed
    assert result["startup_barrier_released"] is delayed
    if not delayed:
        assert result["stop_reason"] == "STARTUP_TIMEOUT"
        assert result["process_tree_termination_verified"] is True


def test_monitoring_handle_failure_never_releases_barrier(tmp_path):
    case = prepared(tmp_path)

    def fail(pid):
        raise OSError("SECRET handle details")

    result = case.run(counter_factory=fail)
    assert result["stop_reason"] == "MONITOR_FAILURE"
    assert result["process_tree_termination_verified"] is True
    assert not result["startup_barrier_released"]


def test_slow_initial_counter_read_cannot_release_after_startup_deadline(tmp_path):
    case = prepared(tmp_path)

    def slow_sample():
        case.clock.value = 2
        return sample()

    case.counter.sample = slow_sample
    result = case.run(limits=Limits(10, 1, 1, 10, startup_seconds=0.5))
    assert result["stop_reason"] == "STARTUP_TIMEOUT"
    assert not result["startup_barrier_released"]


def test_cancellation_during_startup(tmp_path):
    case = prepared(tmp_path)
    (tmp_path / "_cancel").touch()
    result = case.run()
    assert result["stop_reason"] == "CANCELLED"
    assert not (tmp_path / "_start.json").exists()


@pytest.mark.parametrize("where", ["worker_final", "post_exit"])
def test_final_only_native_peak_violation_invalidates_completed_workload(tmp_path, where):
    case = prepared(
        tmp_path,
        values=[
            sample(),
            sample(lifetime_peak_working_set_bytes=2**20) if where == "post_exit" else sample(),
        ],
    )
    if where == "worker_final":
        case.worker["last_worker_native_counters"] = sample(lifetime_peak_working_set_bytes=2**20)
    result = case.run()
    assert result["measurement_completed"] is True
    assert result["complete"] is False
    assert result["resource_reconciliation_status"] == "VIOLATED"
    assert "NATIVE_PEAK_MEMORY_BUDGET" in result["resource_reconciliation"]["violations"]


def test_unavailable_post_exit_is_explicit_and_other_verified_observations_suffice(tmp_path):
    case = prepared(tmp_path, values=[sample(), OSError("counter unavailable")])
    result = case.run()
    assert result["complete"] is True
    assert result["observations"]["post_exit"] is None
    assert "post_exit" in result["resource_reconciliation"]["unavailable_observations"]


def test_unverified_cleanup_cannot_report_success(tmp_path):
    case = prepared(tmp_path)

    def broken(output):
        raise OSError("SECRET")

    case.process.stop = broken
    case.process.returncode = 0
    result = case.run()
    assert not result["worker_termination_verified"] and not result["complete"]
