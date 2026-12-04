"""Final native reconciliation, pinned custody, semantic review and prior-proof checks."""

import copy
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from nfl_quant.diagnostics.remediation_profiling import cli, worker
from nfl_quant.diagnostics.remediation_profiling.artifacts import (
    CustodyFailure,
    DiagnosticError,
    archive,
    checksum,
    diagnostic_digest,
    inventory,
    read_json,
    semantic_compare,
    verify_implementation_bytes,
    write_json,
)
from nfl_quant.diagnostics.remediation_profiling.catalog import REPORTS, SOURCE_FILES
from nfl_quant.diagnostics.remediation_profiling.completion import (
    outcome,
    reconcile,
    verify_prior_profile,
)
from nfl_quant.diagnostics.remediation_profiling.resources import Limits, ResourceGateFailure
from nfl_quant.diagnostics.remediation_profiling.safety import no_database

REPO = Path(__file__).resolve().parents[3]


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


def replace_json(path, value):
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")), encoding="utf-8")


@pytest.mark.parametrize(
    "where,field,reason",
    [
        ("last_parent", "working_set_bytes", "PROCESS_MEMORY_BUDGET"),
        ("last_parent", "private_bytes", "PROCESS_MEMORY_BUDGET"),
        ("last_parent", "lifetime_peak_working_set_bytes", "NATIVE_PEAK_MEMORY_BUDGET"),
        ("worker_final", "lifetime_peak_working_set_bytes", "NATIVE_PEAK_MEMORY_BUDGET"),
        ("post_exit", "lifetime_peak_working_set_bytes", "NATIVE_PEAK_MEMORY_BUDGET"),
    ],
)
def test_reconciliation_observes_each_verified_memory_surface(where, field, reason):
    observations = dict(last_parent=sample(), worker_final=sample(), post_exit=sample())
    observations[where][field] = 2**20
    result = reconcile(Limits(10, 1, 1, 10), 0.1, observations)
    assert result["status"] == "VIOLATED" and reason in result["violations"]
    assert result["private_peak_is_exact"] is False
    assert result["hard_os_resource_enforcement"] is False


def test_previous_violation_cannot_be_cleared_by_lower_samples():
    result = reconcile(
        Limits(10, 1, 1, 10),
        0.1,
        dict(last_parent=sample(), worker_final=sample(), post_exit=None),
        ["PROCESS_MEMORY_BUDGET"],
    )
    assert result["status"] == "VIOLATED" and result["violations"] == ["PROCESS_MEMORY_BUDGET"]


def test_wall_violation_does_not_hide_confirmed_native_peak_violation():
    result = reconcile(
        Limits(1, 1, 1, 10),
        2,
        dict(last_parent=sample(), worker_final=sample(lifetime_peak_working_set_bytes=2**20)),
    )
    assert set(result["violations"]) == {"WALL_BUDGET", "NATIVE_PEAK_MEMORY_BUDGET"}


def test_missing_or_malformed_final_checkpoint_cannot_establish_completion():
    for final in (None, {}, sample(private_bytes=True)):
        result = reconcile(
            Limits(10, 1, 1, 10), 0.1, dict(last_parent=sample(), worker_final=final)
        )
        assert result["status"] == "UNVERIFIED"


def test_successful_reconciliation_distinguishes_missing_post_exit_from_zero():
    result = reconcile(
        Limits(10, 1, 1, 10), 0.1, dict(last_parent=sample(), worker_final=sample(), post_exit=None)
    )
    assert result["status"] == "VERIFIED" and result["unavailable_observations"] == ["post_exit"]
    assert result["native_peak_working_set_bytes"] == 999


@pytest.mark.parametrize(
    "semantic,status,code,eligible",
    [
        ("MATCH", "COMPLETE_MATCH", 0, True),
        ("REVIEW_REQUIRED", "COMPLETE_REVIEW_REQUIRED", 2, False),
    ],
)
def test_semantic_review_is_separate_from_measurement_completion(semantic, status, code, eligible):
    result = outcome(
        measurement_completed=True,
        termination_verified=True,
        resources="VERIFIED",
        custody="VERIFIED",
        semantic=semantic,
    )
    assert result["complete"] and result["measurement_completed"]
    assert result["status"] == status and result["exit_code"] == code
    assert result["progression_eligible"] is eligible and not result["automatic_progression"]


@pytest.fixture
def profile(tmp_path, custody, monkeypatch):
    root = tmp_path / "synthetic-profile"
    work = root / "worker"
    work.mkdir(parents=True)
    binding = dict(
        provenance=dict(diagnostic_sources=[dict(path="synthetic.py", sha256="1" * 64)]),
        archive=archive(custody),
    )
    limits = Limits(10, 1, 1, 10)
    observations = dict(last_parent=sample(), worker_final=sample(), post_exit=None)
    child = dict(
        outcome(
            measurement_completed=True,
            termination_verified=True,
            resources="VERIFIED",
            custody="VERIFIED",
            semantic="MATCH",
        ),
        resource_reconciliation=reconcile(limits, 0.1, observations),
        observations=observations,
        input_binding=binding,
        worker=dict(input_binding=binding, input_custody_status="VERIFIED", synthetic=True),
        worker_identity_verified=True,
        startup_barrier_released=True,
        process_tree_termination_verified=True,
        stop_reason=None,
        launcher_exit_code=0,
    )
    report = read_json(custody / REPORTS[0])
    write_json(work / "discovery_report.json", report)
    write_json(work / "semantic_comparison.json", semantic_compare(report, report))
    write_json(work / "measurement_status.json", child)
    write_json(work / "worker_result.json", child["worker"])
    for name in (
        "stage_metrics",
        "memory_samples",
        "sql_summary",
        "pbp_batch_metrics",
        "query_inventory",
    ):
        write_json(work / (name + ".json"), dict(synthetic_fixture=True))
    write_json(
        work / "custody_verification.json",
        dict(
            status="VERIFIED",
            expected_binding=binding,
            initial_binding=binding,
            final_binding=binding,
        ),
    )
    write_json(
        root / "preflight.json", dict(input_binding=binding, provenance=binding["provenance"])
    )
    write_json(root / "environment.json", dict(provenance=binding["provenance"]))
    args = SimpleNamespace(mode="profile", repo_root=REPO, archive_root=custody)
    monkeypatch.setattr(cli, "capture_custody", lambda *args: copy.deepcopy(binding))
    measurement = dict(mode="profile", worker=child, semantic_comparison_status="MATCH")
    summary = cli.finalize(
        args, root, limits, "synthetic fixture", binding, measurement, [child], 0, clock=lambda: 0.2
    )
    # Explicitly synthetic fixture; public targeted mode always requires kind=live.
    summary.update(workload_kind="synthetic", live_executed=False)

    def seal(rebuild_inventory=True):
        if rebuild_inventory:
            replace_json(root / "artifact_inventory.json", inventory(root))
        summary["artifact_inventory_sha256"] = checksum(root / "artifact_inventory.json")
        summary["summary_fingerprint"] = diagnostic_digest(
            {k: v for k, v in summary.items() if k != "summary_fingerprint"}
        )
        replace_json(root / "profiling_summary.json", summary)

    seal()
    return SimpleNamespace(
        root=root,
        child=child,
        binding=binding,
        limits=limits,
        args=args,
        summary=summary,
        measurement=measurement,
        seal=seal,
    )


def verify(profile, **kw):
    return verify_prior_profile(
        profile.root / "profiling_summary.json",
        profile.binding,
        review_confirmed=kw.get("review", True),
        expected_kind="synthetic",
    )


def test_explicitly_reviewed_valid_synthetic_profile(profile):
    with no_database():
        result = verify(profile)
    assert result["operator_review_asserted"] and not result["operator_authenticated"]


def test_synthetic_profile_does_not_authorize_live_targeted_mode(profile):
    with pytest.raises(DiagnosticError, match="PRIOR_PROFILE_NOT_ELIGIBLE"):
        verify_prior_profile(
            profile.root / "profiling_summary.json", profile.binding, review_confirmed=True
        )


def test_review_confirmation_is_required_even_for_valid_artifacts(profile):
    with pytest.raises(DiagnosticError, match="EXPLICIT_REVIEW"):
        verify(profile, review=False)


def test_invalid_prior_inventory(profile):
    p = profile.root / "artifact_inventory.json"
    entries = read_json(p)
    entries[0]["sha256"] = "0" * 64
    replace_json(p, entries)
    profile.seal(rebuild_inventory=False)
    with pytest.raises(CustodyFailure, match="ARTIFACT_CHECKSUM"):
        verify(profile)


def test_prior_profile_missing_required_measurement_artifacts_is_rejected(profile):
    (profile.root / "worker/stage_metrics.json").unlink()
    profile.seal()
    with pytest.raises(CustodyFailure, match="ARTIFACT_POPULATION"):
        verify(profile)


def test_caller_mode_and_complete_flags_are_not_prior_profile_proof(tmp_path):
    summary = dict(mode="profile", complete=True)
    summary["summary_fingerprint"] = diagnostic_digest(summary)
    write_json(tmp_path / "profiling_summary.json", summary)
    with pytest.raises(CustodyFailure):
        verify_prior_profile(tmp_path / "profiling_summary.json", {}, review_confirmed=True)


def test_confirmed_prestart_floor_violation_is_retained_in_final_status(tmp_path, monkeypatch):
    binding = {"synthetic": True}
    monkeypatch.setattr(
        cli,
        "preflight",
        lambda *args: dict(
            input_binding=binding,
            python="synthetic",
            platform="Windows",
            dependencies={},
            provenance={},
        ),
    )
    monkeypatch.setattr(cli, "capture_custody", lambda *args: binding)

    def floor(*args, **kwargs):
        raise ResourceGateFailure(
            "INITIAL_AVAILABLE_MEMORY_FLOOR",
            ["AVAILABLE_MEMORY_FLOOR"],
            {"available_physical_bytes": 0},
        )

    monkeypatch.setattr("nfl_quant.diagnostics.remediation_profiling.supervisor.spawn", floor)
    output = tmp_path / "blocked-floor"
    assert cli.main(["self-test", "--output", str(output)]) == 1
    result = read_json(output / "profiling_summary.json")
    assert result["resource_reconciliation_status"] == "VIOLATED"
    assert result["resource_reconciliation"]["violations"] == ["AVAILABLE_MEMORY_FLOOR"]


def test_tampered_prior_summary(profile):
    profile.summary["complete"] = False
    replace_json(profile.root / "profiling_summary.json", profile.summary)
    with pytest.raises(CustodyFailure, match="SUMMARY_TAMPERED"):
        verify(profile)


def test_missing_prior_termination_verification(profile):
    profile.child["worker_termination_verified"] = False
    replace_json(profile.root / "worker/measurement_status.json", profile.child)
    replace_json(profile.root / "measurement_summary.json", profile.measurement)
    profile.seal()
    with pytest.raises(DiagnosticError):
        verify(profile)


def test_live_lease_is_retained_when_native_termination_is_unverified(
    profile, tmp_path, monkeypatch
):
    from nfl_quant.diagnostics.remediation_profiling import lifecycle

    releases = []

    class Lease:
        def __init__(self, *args):
            pass

        def close(self, *, verified_cleanup):
            releases.append(verified_cleanup)

    child = copy.deepcopy(profile.child)
    child["worker_termination_verified"] = False
    monkeypatch.setattr(lifecycle, "SingleFlight", Lease)
    monkeypatch.setattr(
        cli,
        "preflight",
        lambda *args: dict(
            input_binding=profile.binding,
            python="synthetic",
            platform="Windows",
            dependencies={},
            provenance=profile.binding["provenance"],
        ),
    )

    def fake_worker(job, output, *args, **kwargs):
        shutil.copytree(profile.root / "worker", output)
        return child

    monkeypatch.setattr("nfl_quant.diagnostics.remediation_profiling.supervisor.spawn", fake_worker)
    with no_database():
        code = cli.main(
            [
                "profile",
                "--output",
                str(tmp_path / "uncertain-termination"),
                "--wall-seconds",
                "10",
                "--process-mib",
                "1",
                "--available-mib",
                "1",
                "--sample-ms",
                "10",
                "--startup-seconds",
                "1",
            ]
        )
    assert code == 1 and releases == [False]


def test_prior_resource_flags_cannot_override_native_observations(profile):
    profile.child["observations"]["worker_final"]["lifetime_peak_working_set_bytes"] = 2**20
    replace_json(profile.root / "worker/measurement_status.json", profile.child)
    replace_json(profile.root / "measurement_summary.json", profile.measurement)
    profile.seal()
    with pytest.raises(DiagnosticError, match="RESOURCES_UNVERIFIED"):
        verify(profile)


def test_prior_profile_provenance_mismatch(profile):
    data = read_json(profile.root / "preflight.json")
    data["input_binding"]["provenance"]["diagnostic_sources"][0]["sha256"] = "0" * 64
    replace_json(profile.root / "preflight.json", data)
    profile.seal()
    with pytest.raises(CustodyFailure, match="PROVENANCE_MISMATCH"):
        verify(profile)


def test_semantic_comparison_is_recomputed_not_trusted(profile):
    from nfl_quant.core.players.remediation.contracts import digest

    p = profile.root / "worker/discovery_report.json"
    report = read_json(p)
    report["source_snapshot_fingerprint"] = "0" * 64
    report["discovery_fingerprint"] = digest(
        {k: v for k, v in report.items() if k not in {"created_at", "discovery_fingerprint"}}
    )
    replace_json(p, report)
    profile.seal()
    with pytest.raises(DiagnosticError, match="SEMANTIC_REVIEW_REQUIRED"):
        verify(profile)


def test_final_parent_custody_failure_preserves_completed_measurement(
    profile, tmp_path, monkeypatch
):
    output = tmp_path / "changed-custody"
    output.mkdir()
    shutil.copytree(profile.root / "worker", output / "worker")
    changed = copy.deepcopy(profile.binding)
    changed["provenance"]["diagnostic_sources"][0]["sha256"] = "0" * 64
    monkeypatch.setattr(cli, "capture_custody", lambda *args: changed)
    result = cli.finalize(
        profile.args,
        output,
        profile.limits,
        "synthetic",
        profile.binding,
        profile.measurement,
        [profile.child],
        0,
        clock=lambda: 0.3,
    )
    assert result["measurement_completed"] and not result["complete"]
    assert result["status"] == "CUSTODY_FAILURE" and result["exit_code"] == 3


@pytest.mark.parametrize(
    "completed,semantic,status,code",
    [
        (True, "REVIEW_REQUIRED", "COMPLETE_REVIEW_REQUIRED", 2),
        (False, "NOT_AVAILABLE", "INCOMPLETE", 1),
    ],
)
def test_final_seal_preserves_evidence_without_automatic_progression(
    profile, tmp_path, completed, semantic, status, code
):
    output = tmp_path / "review-evidence"
    output.mkdir()
    shutil.copytree(profile.root / "worker", output / "worker")
    write_json(output / "discovery_report.json", {"synthetic_evidence": True})
    original = checksum(output / "discovery_report.json")
    child = copy.deepcopy(profile.child)
    child["measurement_completed"] = completed
    child["semantic_comparison_status"] = semantic
    measurement = dict(mode="profile", worker=child, semantic_comparison_status=semantic)
    result = cli.finalize(
        profile.args,
        output,
        profile.limits,
        "synthetic",
        profile.binding,
        measurement,
        [child],
        0,
        clock=lambda: 0.3,
    )
    assert result["status"] == status and result["exit_code"] == code
    assert result["complete"] is completed and not result["progression_eligible"]
    assert checksum(output / "discovery_report.json") == original


def test_wall_expiration_during_artifact_finalization(profile, tmp_path, monkeypatch):
    output = tmp_path / "late-finalization"
    output.mkdir()
    shutil.copytree(profile.root / "worker", output / "worker")
    clock = SimpleNamespace(value=0.2)
    original = cli.write_json

    def write(path, value):
        original(path, value)
        if path.name == "artifact_inventory.json":
            clock.value = 11

    monkeypatch.setattr(cli, "write_json", write)
    result = cli.finalize(
        profile.args,
        output,
        profile.limits,
        "synthetic",
        profile.binding,
        profile.measurement,
        [profile.child],
        0,
        clock=lambda: clock.value,
    )
    assert result["measurement_completed"] and not result["complete"]
    assert result["resource_reconciliation_status"] == "VIOLATED"
    assert "WALL_BUDGET" in result["resource_reconciliation"]["violations"]


def test_missing_measurement_artifact_prevents_final_completion(profile, tmp_path):
    output = tmp_path / "missing-measurement"
    output.mkdir()
    shutil.copytree(profile.root / "worker", output / "worker")
    (output / "worker/stage_metrics.json").unlink()
    result = cli.finalize(
        profile.args,
        output,
        profile.limits,
        "synthetic",
        profile.binding,
        profile.measurement,
        [profile.child],
        0,
        clock=lambda: 0.3,
    )
    assert result["measurement_artifacts_status"] == "INCOMPLETE"
    assert not result["measurement_completed"] and not result["progression_eligible"]


def test_last_preseal_custody_check_detects_changes_after_inventory(profile, tmp_path, monkeypatch):
    output = tmp_path / "late-custody"
    output.mkdir()
    changed = copy.deepcopy(profile.binding)
    changed["provenance"]["diagnostic_sources"][0]["sha256"] = "0" * 64
    calls = iter([profile.binding, changed])
    monkeypatch.setattr(cli, "capture_custody", lambda *args: next(calls))
    result = cli.finalize(
        profile.args,
        output,
        profile.limits,
        "synthetic",
        profile.binding,
        profile.measurement,
        [profile.child],
        0,
        clock=lambda: 0.3,
    )
    assert result["status"] == "CUSTODY_FAILURE" and not result["progression_eligible"]
    assert result["final_input_binding"] == changed


def test_changed_implementation_bytes_are_rejected_before_imports(tmp_path):
    rows = []
    for name in SOURCE_FILES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic source")
        rows.append(dict(path=name, sha256=checksum(path)))
    folder = tmp_path / "src/nfl_quant/diagnostics/remediation_profiling"
    folder.mkdir(parents=True)
    diagnostic = folder / "synthetic.py"
    diagnostic.write_text("synthetic diagnostic")
    script = tmp_path / "scripts/diagnostics/profile_player_identity_remediation.py"
    script.parent.mkdir(parents=True)
    script.write_text("synthetic CLI")
    binding = dict(
        accepted_sources=rows,
        diagnostic_sources=[
            dict(path=p.relative_to(tmp_path).as_posix(), sha256=checksum(p))
            for p in (diagnostic, script)
        ],
    )
    verify_implementation_bytes(tmp_path, binding)
    diagnostic.write_text("changed diagnostic")
    with pytest.raises(CustodyFailure, match="IMPLEMENTATION_BYTES_CHANGED"):
        verify_implementation_bytes(tmp_path, binding)


@pytest.mark.parametrize("change", ["archive", "diagnostic"])
def test_worker_final_custody_change_preserves_report(custody, tmp_path, monkeypatch, change):
    from nfl_quant.diagnostics.remediation_profiling import synthetic

    output = tmp_path / "worker"
    output.mkdir()
    state = dict(changed=False)

    def capture(*args):
        return dict(
            archive=archive(custody),
            provenance=dict(
                sha256="0" * 64 if state["changed"] and change == "diagnostic" else "1" * 64
            ),
        )

    binding = capture()
    monkeypatch.setattr(worker, "capture_custody", capture)
    monkeypatch.setattr(worker, "await_start", lambda *args: None)
    monkeypatch.setattr(worker, "verify_implementation_bytes", lambda *args: None)
    monkeypatch.setattr(
        worker, "WindowsProcess", lambda: SimpleNamespace(sample=sample, close=lambda: None)
    )
    original = synthetic.run

    def run(*args):
        report = original(*args)
        state["changed"] = True
        if change == "archive":
            (custody / "other-0.json").write_text("changed during synthetic workload")
        return report

    monkeypatch.setattr(synthetic, "run", run)
    assert (
        worker.execute(
            dict(
                mode="synthetic",
                detailed=True,
                repo=str(REPO),
                archive=str(custody),
                input_binding=binding,
            ),
            output,
            "synthetic",
        )
        == 1
    )
    result = read_json(output / "worker_result.json")
    assert result["measurement_completed"] and result["input_custody_status"] == "FAILED"
    assert (output / "discovery_report.json").exists()


def test_worker_initial_archive_mismatch_prevents_discovery(custody, tmp_path, monkeypatch):
    from nfl_quant.diagnostics.remediation_profiling import synthetic

    output = tmp_path / "worker"
    output.mkdir()
    binding = dict(archive=archive(custody), provenance={})
    expected = copy.deepcopy(binding)
    expected["archive"]["inventory_sha256"] = "0" * 64
    monkeypatch.setattr(worker, "capture_custody", lambda *args: binding)
    monkeypatch.setattr(worker, "await_start", lambda *args: None)
    monkeypatch.setattr(worker, "verify_implementation_bytes", lambda *args: None)
    monkeypatch.setattr(
        worker, "WindowsProcess", lambda: SimpleNamespace(sample=sample, close=lambda: None)
    )

    def forbidden(*args):
        pytest.fail("discovery before input custody match")

    monkeypatch.setattr(synthetic, "run", forbidden)
    worker.execute(
        dict(
            mode="synthetic",
            detailed=True,
            repo=str(REPO),
            archive=str(custody),
            input_binding=expected,
        ),
        output,
        "synthetic",
    )
    result = read_json(output / "worker_result.json")
    assert not result["measurement_completed"] and result["error"] == "CUSTODY_FAILURE"


def test_cancellation_before_engine_construction(tmp_path, monkeypatch):
    from nfl_quant.diagnostics.remediation_profiling import sql

    def capture(*args):
        (tmp_path / "_cancel").touch()
        return {"synthetic": True, "provenance": {}}

    monkeypatch.setattr(worker, "capture_custody", capture)
    monkeypatch.setattr(worker, "await_start", lambda *args: None)
    monkeypatch.setattr(worker, "verify_implementation_bytes", lambda *args: None)
    monkeypatch.setattr(
        worker, "WindowsProcess", lambda: SimpleNamespace(sample=sample, close=lambda: None)
    )
    calls = []

    def forbidden(*args):
        calls.append("engine")
        raise AssertionError("engine during cancellation")

    monkeypatch.setattr(sql, "live_engine", forbidden)
    with no_database():
        worker.execute(
            dict(
                mode="profile",
                detailed=True,
                repo=str(REPO),
                archive=str(tmp_path),
                input_binding={"synthetic": True, "provenance": {}},
            ),
            tmp_path,
            "synthetic",
        )
    assert not calls and not read_json(tmp_path / "worker_result.json")["measurement_completed"]
