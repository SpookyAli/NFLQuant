"""Synthetic envelopes, clock accounting and guard contracts; no live database."""

from types import SimpleNamespace

import pytest

from nfl_quant.diagnostics.remediation_profiling.artifacts import DiagnosticError
from nfl_quant.diagnostics.remediation_profiling.metrics import Recorder, batch_summary
from nfl_quant.diagnostics.remediation_profiling.resources import Limits, WindowsProcess
from nfl_quant.diagnostics.remediation_profiling.sql import SafetyViolation


def test_nested_exclusive_and_exception_finalization():
    clock = SimpleNamespace(value=0)
    recorder = Recorder(clock=lambda: clock.value, cpu=lambda: clock.value / 2)
    with pytest.raises(ValueError, match="synthetic"):
        with recorder.stage("outer", coarse=False):
            clock.value = 2
            with recorder.stage("inner", coarse=False):
                clock.value = 5
            clock.value = 8
            raise ValueError("synthetic")
    outer, inner = (recorder.metrics[k] for k in ("outer", "inner"))
    assert outer["inclusive_wall_seconds"] == 8
    assert outer["exclusive_wall_seconds"] == 5
    assert outer["exclusive_cpu_seconds"] == 2.5
    assert inner["inclusive_wall_seconds"] == 3
    assert outer["failures"] == 1 and inner["failures"] == 0
    assert not recorder.stack


def test_stage_memory_is_native_entry_exit_not_peak_difference():
    entries = iter(
        [
            dict(working_set_bytes=10, lifetime_peak_working_set_bytes=100),
            dict(working_set_bytes=20, lifetime_peak_working_set_bytes=100),
        ]
    )
    recorder = Recorder(process=SimpleNamespace(sample=lambda: next(entries)))
    with recorder.stage("stage"):
        pass
    metric = recorder.metrics["stage"]
    assert metric["first_entry_memory"]["working_set_bytes"] == 10
    assert metric["last_exit_memory"]["working_set_bytes"] == 20
    assert "allocation_bytes" not in metric


def test_memory_instrumentation_failure_cannot_be_swallowed_as_query_failure():
    def fail():
        raise RuntimeError("SECRET")

    recorder = Recorder(process=SimpleNamespace(sample=fail))
    with pytest.raises(SafetyViolation, match="MEMORY_COUNTER_FAILED"):
        with recorder.stage("stage"):
            pytest.fail("work must not start")


def test_heartbeat_failure_is_fatal(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise PermissionError("SECRET")

    monkeypatch.setattr(type(tmp_path), "write_text", fail)
    with pytest.raises(SafetyViolation, match="HEARTBEAT_FAILED"):
        Recorder(tmp_path).heartbeat()


@pytest.mark.parametrize(
    "values",
    [
        (0, 1, 1, 10),
        (1, -1, 1, 10),
        (1, 1, 0, 10),
        (1, 1, 1, 9),
        (1, 1, 1, 10001),
        (float("inf"), 1, 1, 10),
        (float("nan"), 1, 1, 10),
        (True, 1, 1, 10),
        (1, "2", 1, 10),
        (100000, 1, 1, 10),
    ],
)
def test_invalid_limits(values):
    with pytest.raises(DiagnosticError):
        Limits(*values)


@pytest.mark.parametrize("startup", [0, -1, True, float("inf"), float("nan")])
def test_invalid_startup_timeout_is_rejected(startup):
    with pytest.raises(DiagnosticError):
        Limits(10, 1, 1, 10, startup_seconds=startup)


def test_budgets_distinguish_private_working_set_and_available_floor():
    limits = Limits(10, 1, 1, 10)
    sample = dict(working_set_bytes=10, private_bytes=20, available_physical_bytes=2**30)
    assert limits.violation(1, sample) is None
    assert limits.violation(10, sample) == "WALL_BUDGET"
    for name in ("working_set_bytes", "private_bytes"):
        assert limits.violation(1, dict(sample, **{name: 2**20})) == "PROCESS_MEMORY_BUDGET"
    assert limits.violation(1, dict(sample, available_physical_bytes=0)) == "AVAILABLE_MEMORY_FLOOR"


def test_batch_accounting_percentiles_and_terminal_behavior():
    clock = SimpleNamespace(value=2)
    recorder = Recorder(clock=lambda: clock.value)
    recorder.pending_batch = dict(start=0, rows=2000, execute_seconds=0.25, consume_seconds=0.5)
    recorder.close_batch()
    clock.value = 3
    recorder.pending_batch = dict(
        start=2, rows=0, execute_seconds=0.1, consume_seconds=0.1, consume_completed=True
    )
    recorder.close_batch()
    summary = batch_summary(recorder)
    assert summary["nonempty_batches"] == 1 and summary["terminal_empty_batch"] is True
    assert summary["latency_seconds"]["p95"] == 2
    assert summary["batches"][0]["python_and_transaction_seconds"] == 1.25


def test_windows_native_counters_are_available():
    import os

    if os.name != "nt":
        pytest.skip("Native Windows capability test")
    process = WindowsProcess()
    try:
        sample = process.sample()
        assert sample["lifetime_peak_working_set_bytes"] >= sample["working_set_bytes"] > 0
        assert sample["private_bytes"] > 0 and sample["available_physical_bytes"] > 0
        assert sample["process_cpu_seconds"] >= 0
    finally:
        process.close()
