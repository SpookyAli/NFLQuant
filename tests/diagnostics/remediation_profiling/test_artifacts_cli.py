"""Custody, default no-DB dispatch, exclusive output and strict mode configuration."""

from pathlib import Path

import pytest

from nfl_quant.diagnostics.remediation_profiling import artifacts, cli
from nfl_quant.diagnostics.remediation_profiling.artifacts import (
    DiagnosticError,
    archive,
    checksum,
    new_output,
    provenance,
    read_json,
    write_json,
)
from nfl_quant.diagnostics.remediation_profiling.catalog import MANIFEST, REPORTS
from nfl_quant.diagnostics.remediation_profiling.safety import no_database
from nfl_quant.diagnostics.remediation_profiling.sql import SafetyViolation
from nfl_quant.diagnostics.remediation_profiling.synthetic import SyntheticEngine, evidence, run

REPO = Path(__file__).resolve().parents[3]


@pytest.fixture
def custody(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    with no_database():
        report = run(SyntheticEngine(), evidence(fixture))
    names = [MANIFEST, *REPORTS, *(f"other-{i}.json" for i in range(6))]
    entries = []
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, report if name in REPORTS else dict(synthetic=True))
        entries.append(
            dict(
                Target=str(path),
                Source="NOT_READ",
                Bytes=path.stat().st_size,
                SHA256=checksum(path).upper(),
            )
        )
    write_json(root / "archive_inventory.json", entries)
    return root


def test_nine_checksums_reports_and_archive_preservation(custody):
    before = {p: (p.stat().st_mtime_ns, checksum(p)) for p in custody.rglob("*") if p.is_file()}
    result = archive(custody)
    assert len(result["verified"]) == 9 and result["report_comparison"]["semantic_match"]
    assert result["source_id"] == 99 and result["candidate_filter"] == ["00-9999999"]
    assert result["selections"] == [dict(season=2030, ingestion_run_id=9001)]
    assert before == {p: (p.stat().st_mtime_ns, checksum(p)) for p in before}


def test_archive_tampering_is_rejected(custody):
    (custody / "other-0.json").write_text("changed")
    with pytest.raises(DiagnosticError, match="ARCHIVE_CHECKSUM_MISMATCH"):
        archive(custody)


def test_archive_target_escape_is_rejected(custody, tmp_path):
    path = custody / "archive_inventory.json"
    entries = read_json(path)
    outside = tmp_path / "outside.json"
    outside.write_text("outside")
    entries[0]["Target"] = str(outside)
    path.write_text(__import__("json").dumps(entries))
    with pytest.raises(DiagnosticError, match="ARCHIVE_PATH_INVALID"):
        archive(custody)


def test_output_collision_and_archive_output_are_rejected(tmp_path):
    repo = tmp_path / "repo"
    archive_root = tmp_path / "archive"
    output = new_output(tmp_path / "output", repo, archive_root)
    write_json(output / "sentinel.json", dict(unchanged=True))
    before = checksum(output / "sentinel.json")
    with pytest.raises(DiagnosticError, match="OUTPUT_EXISTS"):
        new_output(output, repo, archive_root)
    with pytest.raises(DiagnosticError, match="OUTPUT_INSIDE_ARCHIVE"):
        new_output(archive_root / "new", repo, archive_root)
    assert checksum(output / "sentinel.json") == before
    with pytest.raises(FileExistsError):
        write_json(output / "sentinel.json", {})


def test_tracked_content_cannot_be_used_for_diagnostics(tmp_path):
    with pytest.raises(DiagnosticError, match="OUTPUT_MUST_BE_UNTRACKED"):
        new_output(REPO / "docs/diagnostic-test-output", REPO, tmp_path / "archive")


def test_accepted_sources_have_exact_provenance():
    result = provenance(REPO)
    assert len(result["accepted_sources"]) >= 13
    assert result["merged_baseline"] == "cf8e41d3872ba7303f0676462ee44b21809c644c"


@pytest.mark.parametrize(
    "arguments",
    [
        ["baseline"],
        ["profile"],
        ["targeted"],
        ["preflight", "--wall-seconds", "10"],
        [
            "targeted",
            "--wall-seconds",
            "10",
            "--process-mib",
            "1",
            "--available-mib",
            "1",
            "--sample-ms",
            "10",
        ],
        ["preflight", "--review-confirmed"],
    ],
)
def test_live_or_partial_configuration_rejected_before_work(arguments):
    with pytest.raises(DiagnosticError):
        cli.configuration(cli.parser().parse_args(arguments))


def test_default_preflight_never_calls_live_or_worker_dispatch(monkeypatch, tmp_path, capsys):
    calls = []

    def no_db_preflight(args, limits, origin):
        assert args.mode == "preflight"
        calls.append("preflight")
        return dict(python="synthetic", platform="Windows", dependencies={}, provenance={})

    def forbidden(*args, **kwargs):
        raise AssertionError("Worker dispatch in default mode")

    monkeypatch.setattr(cli, "preflight", no_db_preflight)
    monkeypatch.setattr("nfl_quant.diagnostics.remediation_profiling.supervisor.spawn", forbidden)
    with no_database():
        result = cli.main(["--output", str(tmp_path / "output"), "--repo-root", str(REPO)])
    assert result == 0 and calls == ["preflight"]
    assert "PASS preflight" in capsys.readouterr().out
    assert read_json(tmp_path / "output/profiling_summary.json")["live_executed"] is False


def test_preflight_has_active_engine_tripwire(monkeypatch, tmp_path):
    from nfl_quant.db import engine

    def attempted_engine(repo):
        engine.build_engine()

    monkeypatch.setattr(cli, "provenance", attempted_engine)
    args = cli.parser().parse_args(["--repo-root", str(REPO), "--archive-root", str(tmp_path)])
    limits, origin = cli.configuration(args)
    with pytest.raises(SafetyViolation, match="NO_DATABASE_TRIPWIRE"):
        cli.preflight(args, limits, origin)


def test_secret_safe_failure_artifact(monkeypatch, tmp_path, capsys):
    def fail(*args, **kwargs):
        raise RuntimeError("SECRET postgres://username:password@host/database")

    monkeypatch.setattr(cli, "preflight", fail)
    assert cli.main(["--output", str(tmp_path / "output")]) == 1
    output = capsys.readouterr()
    assert "SECRET" not in output.out + output.err
    summary = read_json(tmp_path / "output/profiling_summary.json")
    assert summary == dict(
        complete=False, mode="preflight", status="INCOMPLETE", error="DIAGNOSTIC_FAILURE"
    )
    assert artifacts.inventory(tmp_path / "output")
