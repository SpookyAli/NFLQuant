"""New dispatch preconditions with the unchanged accepted lifecycle/resource primitives."""

import copy

import pytest

from nfl_quant.diagnostics.remediation_memory_comparison import supervisor, worker
from nfl_quant.diagnostics.remediation_memory_comparison.contracts import ContractError
from nfl_quant.diagnostics.remediation_profiling.artifacts import DiagnosticError, read_json
from nfl_quant.diagnostics.remediation_profiling.completion import reconcile
from nfl_quant.diagnostics.remediation_profiling.lifecycle import SingleFlight
from nfl_quant.diagnostics.remediation_profiling.resources import Limits
from nfl_quant.diagnostics.remediation_profiling.supervisor import monitor


def test_legacy_and_comparative_share_identical_monitor_and_lease_domain():
    assert supervisor.monitor is monitor
    assert supervisor.SingleFlight is SingleFlight


def test_real_lease_contention_across_harnesses(tmp_path):
    first = SingleFlight(tmp_path, "first")
    try:
        with pytest.raises(DiagnosticError, match="LIVE_SINGLE_FLIGHT_BLOCKED"):
            supervisor.SingleFlight(tmp_path, "second")
    finally:
        first.close(verified_cleanup=True)
    assert not first.path.exists()


def test_live_spawn_without_owned_lease_never_launches(tmp_path, monkeypatch):
    def forbidden(*a, **kw):
        raise AssertionError("Unexpected process/counter construction")

    monkeypatch.setattr(supervisor, "ContainedProcess", forbidden)
    monkeypatch.setattr(supervisor, "WindowsProcess", forbidden)
    with pytest.raises(ContractError, match="SINGLE_FLIGHT"):
        supervisor.spawn(
            dict(purpose="live", settings_root=str(tmp_path)),
            tmp_path / "run",
            Limits(900, 12288, 8192, 100, 30),
        )


def test_barrier_failure_prevents_source_verification_and_engine_access(tmp_path, monkeypatch):
    events = []

    def barrier(*a):
        events.append("barrier")
        raise ContractError("STARTUP_REJECTED")

    def forbidden(*a):
        raise AssertionError("Executed before accepted barrier")

    monkeypatch.setattr(worker, "await_start", barrier)
    monkeypatch.setattr(worker, "validate", forbidden)
    job = dict(arm="candidate", ordinal=2, mode="minimal", purpose="synthetic", input_binding={})
    assert worker.execute(job, tmp_path, "job-binding") == 1
    assert events == ["barrier"]
    value = read_json(tmp_path / "worker_result.json")
    assert not value["measurement_completed"] and value["input_custody_status"] != "VERIFIED"


def test_guard_before_process_creation_and_fixed_dispatch(tmp_path, monkeypatch):
    from nfl_quant.diagnostics.remediation_memory_comparison import campaign, contracts

    monkeypatch.setattr(campaign, "active", lambda *a: None)
    monkeypatch.setattr(contracts, "load_json", lambda *a: {})
    limits = Limits(900, 12288, 8192, 100, 30)
    events = []

    class Native:
        def sample(self):
            events.append("sample")
            return dict(available_physical_bytes=32 * 2**30)

        def close(self):
            events.append("counter-close")

    class Process:
        pid = 123
        job_name = "fixed-job"

        def __init__(self, command, **kwargs):
            events.append("spawn")
            self.command = command
            assert command[1:3] == [
                "-m",
                "nfl_quant.diagnostics.remediation_memory_comparison.worker",
            ]

        def close(self):
            events.append("process-close")

    monkeypatch.setattr(supervisor, "WindowsProcess", Native)
    monkeypatch.setattr(supervisor, "ContainedProcess", Process)
    monkeypatch.setattr(supervisor, "monitor", lambda *a, **kw: dict(synthetic=True))
    job = dict(
        purpose="synthetic",
        repo=str(tmp_path),
        settings_root=str(tmp_path),
        input_binding={},
        campaign_root=str(tmp_path),
        manifest_path=str(tmp_path / "manifest.json"),
        attempt=dict(output=str(tmp_path)),
    )
    assert supervisor.spawn(job, tmp_path / "worker", limits) == dict(synthetic=True)
    assert events == ["sample", "counter-close", "spawn", "process-close"]


@pytest.mark.parametrize("field", ["lifetime_peak_working_set_bytes", "private_bytes"])
def test_native_peak_and_private_violations_are_sticky(field):
    limits = Limits(900, 128, 64, 100, 30)
    normal = dict(
        working_set_bytes=1,
        lifetime_peak_working_set_bytes=1,
        private_bytes=1,
        available_physical_bytes=1024 * 2**20,
        process_cpu_seconds=1,
    )
    peak = copy.deepcopy(normal)
    peak[field] = 129 * 2**20
    first = reconcile(limits, 1, dict(last_parent=peak, worker_final=peak))
    assert first["status"] == "VIOLATED"
    second = reconcile(
        limits, 2, dict(last_parent=normal, worker_final=normal), first["violations"]
    )
    assert second["status"] == "VIOLATED" and second["violations"] == first["violations"]


def test_missing_counters_never_become_verified_zeroes():
    resources = reconcile(
        Limits(900, 12288, 8192, 100, 30), 1, dict(last_parent=None, worker_final=None)
    )
    assert (
        resources["status"] == "UNVERIFIED" and resources["native_peak_working_set_bytes"] is None
    )


def test_wrong_worker_mode_is_sticky_and_prevents_native_or_workload_start(
    manifest, tmp_path, monkeypatch
):
    from nfl_quant.diagnostics.remediation_profiling.artifacts import diagnostic_digest, write_json

    path = tmp_path / "manifest.json"
    write_json(path, manifest)
    monkeypatch.setattr(worker, "await_start", lambda *a: None)

    def forbidden(*a, **kw):
        raise AssertionError("Native/workload start on invalid private job")

    monkeypatch.setattr(worker, "WindowsProcess", forbidden)
    job = dict(
        arm="candidate",
        ordinal=2,
        mode="wrong",
        purpose="synthetic",
        repo=manifest["arms"]["candidate"]["root"],
        settings_root=manifest["settings_root"],
        manifest_path=str(path),
        input_binding=dict(manifest_digest=diagnostic_digest(manifest)),
    )
    assert worker.execute(job, tmp_path, "job") == 1
    result = read_json(tmp_path / "worker_result.json")
    assert result["error"] == "CUSTODY_FAILURE"
    assert result["input_custody_status"] == "FAILED"  # Final verification cannot erase it.
    assert not result["measurement_completed"]
