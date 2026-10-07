"""Synthetic weekly workflow gates, publication verification, and evidence."""

import csv
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from nfl_quant.diagnostics.pbp_game_coverage import PbpGameCoverageReport
from nfl_quant.operations import spread_home_margin_weekly as w
from nfl_quant.operations import weekly_support as support

CUT = datetime(2026, 10, 9, tzinfo=UTC)
ORDER = (
    ("schedule_ingestion", "ingest_schedules"),
    ("core_publication", "publish_core_games"),
    ("prior_week_evidence", "load_prior_week_state"),
    ("pbp_ingestion", "ingest_pbp"),
    ("pbp_coverage", "validate_pbp_game_coverage"),
    ("core_play_events", "publish_core_play_events"),
    ("team_game_pbp", "publish_team_game_pbp_features"),
    ("pregame_publication", "publish_team_game_pregame_pbp_features"),
    ("pregame_validation", "validate_pregame_pbp"),
    ("matrix_publication", "publish_game_model_matrix"),
    ("matrix_validation", "validate_weekly_matrix"),
    ("historical_elo_publication", "publish_elo_context"),
    ("historical_elo_validation", "validate_elo_context"),
    ("prospective_elo_publication", "publish_elo_prospective"),
    ("prospective_elo_validation", "validate_elo_prospective"),
    ("readiness", "validate_readiness"),
)


@dataclass(frozen=True)
class Ready:
    cutoff_at: datetime = CUT
    training_games: int = 7
    scheduled_targets: int = 2
    violation_count: int = 0
    ready: bool = True


@dataclass(frozen=True)
class Validation:
    violation_count: int = 0


def published(tmp_path):
    manifest = dict(
        model_version="spread_home_margin_ridge_elo_v1",
        matrix_version="game_matrix_v1",
        historical_elo_version="team_game_elo_context_v1",
        prospective_elo_version="team_game_elo_prospective_v1",
        target_season=2026,
        target_week=5,
        target_rows=2,
        training_rows=7,
        training_cutoff_at=CUT.isoformat(),
        target_game_ids=[10, 11],
    )
    paths = {name: tmp_path / name for name in ("manifest", "predictions", "artifact")}
    paths["manifest"].write_text(json.dumps(manifest), encoding="utf-8")
    with paths["predictions"].open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["game_id", "predicted_home_margin"])
        writer.writeheader()
        writer.writerows(
            [
                dict(game_id=10, predicted_home_margin=1.5),
                dict(game_id=11, predicted_home_margin=-2),
            ]
        )
    paths["artifact"].write_bytes(b"not a joblib object; verification must not deserialize")
    return SimpleNamespace(
        manifest=manifest, **{f"{name}_path": path for name, path in paths.items()}
    )


@pytest.fixture
def workflow(monkeypatch, tmp_path):
    calls, mocks = [], {}
    state = support.RepositoryState("main", "abc", "abc", True)
    repository = Mock(return_value=state)
    monkeypatch.setattr(w, "repository_state", repository)
    reports = dict(
        load_prior_week_state=w.PriorWeekState(4, 13, 12, 1, 0),
        validate_pbp_game_coverage=PbpGameCoverageReport(
            (2026,),
            20,
            2,
            ((2026, 2, 20),),
            (("final", 12), ("scheduled", 1)),
            (),
            (),
            (),
            ("diagnostic",),
            (("play_id_non_integer", 0),),
        ),
        validate_pregame_pbp=Validation(),
        validate_weekly_matrix=w.MatrixReport(13, 13, ()),
        validate_elo_context=dict(violation_count=0, actual_team_rows=24, expected_team_rows=24),
        validate_elo_prospective=dict(violation_count=0, actual_team_rows=2, expected_team_rows=2),
        validate_readiness=Ready(),
    )
    for _, name in ORDER:
        mock = Mock(return_value=reports.get(name, {"rows_changed": 2}))

        def track(*args, _name=name, _mock=mock):
            calls.append((_name, args))
            return _mock(*args)

        monkeypatch.setattr(w, name, track)
        mocks[name] = mock
    champion = Mock(side_effect=lambda *args: published(tmp_path))
    monkeypatch.setattr(w, "run_spread_home_margin_champion", champion)
    return SimpleNamespace(
        calls=calls,
        mocks=mocks,
        champion=champion,
        repository=repository,
        root=tmp_path / "evidence",
        engine=object(),
    )


def run(workflow, **kwargs):
    return w.run_weekly_champion(workflow.engine, 2026, 5, evidence_dir=workflow.root, **kwargs)


def test_prepare_order_shared_engine_and_evidence(workflow, capsys):
    confirm = Mock(side_effect=AssertionError("No prepare prompt"))
    result = run(workflow, confirm=confirm)
    assert result.final_status == "PREPARE_PASS" and result.exit_code == 0
    assert [name for name, _ in workflow.calls] == [name for _, name in ORDER]
    for name, args in workflow.calls:
        assert args == (
            (workflow.engine, 2026, 5)
            if name in ("load_prior_week_state", "validate_readiness")
            else (workflow.engine, [2026])
        )
        workflow.mocks[name].assert_called_once()
    workflow.champion.assert_not_called()
    confirm.assert_not_called()
    assert "STRUCTURALLY READY — DO NOT FINAL-PUBLISH YET" in capsys.readouterr().out
    evidence = json.loads(result.evidence_path.read_text())
    assert evidence["runner_version"] == w.WEEKLY_RUNNER_VERSION
    assert evidence["final_status"] == "PREPARE_PASS"
    assert evidence["publication_authorized"] is False
    assert evidence["rollback_used"] is False
    assert evidence["champion"] is None
    assert evidence["prior_week_state"]["scheduled_games"] == 1
    assert not (workflow.root.parent / "artifact").exists()
    assert datetime.fromisoformat(evidence["run_started_at"]).utcoffset().total_seconds() == 0


@pytest.mark.parametrize(
    "state",
    [
        support.RepositoryState("feature", "a", "a", True),
        support.RepositoryState("main", "a", "a", False),
        support.RepositoryState("main", "a", "b", True),
    ],
)
def test_repository_rejected_before_ingestion(workflow, state):
    workflow.repository.return_value = state
    result = run(workflow)
    assert result.exit_code == 1 and result.evidence["error_stage"] == "repository"
    assert not workflow.calls
    assert result.evidence["repository"]["branch"] == state.branch
    workflow.champion.assert_not_called()


@pytest.mark.parametrize("name", [name for _, name in ORDER])
def test_any_phase_exception_stops_downstream_and_redacts(workflow, name):
    workflow.mocks[name].side_effect = RuntimeError("postgresql://user:secret@host/db")
    confirm = Mock()
    result = run(workflow, publish=True, confirm=confirm)
    assert result.exit_code == 1
    assert workflow.calls[-1][0] == name
    assert len(workflow.calls) == [n for _, n in ORDER].index(name) + 1
    workflow.champion.assert_not_called()
    confirm.assert_not_called()
    text = result.evidence_path.read_text()
    assert "secret" not in text and "postgresql" not in text
    assert json.loads(text)["final_status"] == "FAILED"


@pytest.mark.parametrize(
    "name,bad",
    [
        ("validate_pbp_game_coverage", Validation(1)),
        ("validate_pregame_pbp", Validation(1)),
        ("validate_weekly_matrix", w.MatrixReport(13, 12, ())),
        ("validate_weekly_matrix", w.MatrixReport(13, 13, ("bad",))),
        (
            "validate_elo_context",
            dict(violation_count=1, actual_team_rows=24, expected_team_rows=24),
        ),
        (
            "validate_elo_context",
            dict(violation_count=0, actual_team_rows=23, expected_team_rows=24),
        ),
        (
            "validate_elo_prospective",
            dict(violation_count=1, actual_team_rows=2, expected_team_rows=2),
        ),
        (
            "validate_elo_prospective",
            dict(violation_count=0, actual_team_rows=1, expected_team_rows=2),
        ),
        ("validate_readiness", Ready(violation_count=1, ready=False)),
    ],
)
def test_gate_failure(workflow, name, bad):
    workflow.mocks[name].return_value = bad
    result = run(workflow, publish=True, confirm=Mock())
    assert result.exit_code == 1
    assert workflow.calls[-1][0] == name
    workflow.champion.assert_not_called()


@pytest.mark.parametrize(
    "decision",
    [
        "",
        "no",
        "final publication ready",
        " FINAL PUBLICATION READY",
        "FINAL PUBLICATION READY\n",
        EOFError(),
        KeyboardInterrupt(),
    ],
)
def test_publication_not_authorized(workflow, decision):
    def confirm(prompt):
        assert len(workflow.calls) == len(ORDER)
        assert prompt == "Type FINAL PUBLICATION READY to continue:"
        if isinstance(decision, BaseException):
            raise decision
        return decision

    result = run(workflow, publish=True, confirm=confirm)
    assert result.final_status == "PUBLICATION_NOT_AUTHORIZED" and result.exit_code == 2
    assert not result.evidence["publication_authorized"]
    workflow.champion.assert_not_called()
    assert json.loads(result.evidence_path.read_text())["publication_authorized"] is False


def test_publish_full_pipeline_exact_confirmation_and_hashes(workflow, capsys):
    prepare = run(workflow)
    workflow.calls.clear()
    for mock in workflow.mocks.values():
        mock.reset_mock()
    result = run(workflow, publish=True, confirm=lambda prompt: w.CONFIRMATION)
    assert result.final_status == "PUBLICATION_PASS" and result.exit_code == 0
    assert len(workflow.calls) == len(ORDER)
    workflow.champion.assert_called_once_with(workflow.engine, 2026, 5)
    evidence = json.loads(result.evidence_path.read_text())
    assert evidence["publication_authorized"] and not evidence["rollback_used"]
    assert evidence["champion"]["champion_contract"] == "spread_home_margin_champion_v1"
    for name, digest in evidence["hashes"].items():
        assert (
            digest == hashlib.sha256((workflow.root.parent / name).read_bytes()).hexdigest().upper()
        )
    assert result.evidence_path != prepare.evidence_path
    assert "It does not prove the prior-week publication policy." in capsys.readouterr().out


def test_champion_exception_no_fallback(workflow):
    error = RuntimeError("Active failed")
    workflow.champion.side_effect = error
    result = run(workflow, publish=True, confirm=lambda prompt: w.CONFIRMATION)
    assert result.exit_code == 1 and result.evidence["error_stage"] == "champion"
    assert result.evidence["rollback_used"] is False
    assert result.evidence["publication_authorized"] is True


def test_verification_failure_records_failure(workflow):
    def broken(*args):
        response = published(workflow.root.parent)
        response.artifact_path.unlink()
        return response

    workflow.champion.side_effect = broken
    result = run(workflow, publish=True, confirm=lambda prompt: w.CONFIRMATION)
    assert result.exit_code == 1
    assert result.evidence["error_stage"] == "output_verification"


def test_evidence_write_failure_is_visible_preserves_outputs(workflow, monkeypatch, capsys):
    monkeypatch.setattr(w, "write_evidence", Mock(side_effect=OSError("secret path")))
    result = run(workflow, publish=True, confirm=lambda prompt: w.CONFIRMATION)
    assert result.exit_code == 1 and result.evidence_path is None
    assert result.evidence["error_stage"] == "evidence_write"
    assert (workflow.root.parent / "artifact").exists()
    assert "Evidence write failed" in capsys.readouterr().out


@pytest.mark.parametrize(
    "field,value",
    [
        ("model_version", "wrong"),
        ("matrix_version", "wrong"),
        ("historical_elo_version", "wrong"),
        ("prospective_elo_version", "wrong"),
        ("target_season", 2025),
        ("target_week", 6),
        ("target_rows", 3),
        ("training_rows", 8),
        ("training_cutoff_at", "2026-10-10T00:00:00+00:00"),
        ("target_game_ids", [10, 10]),
        ("target_game_ids", [10]),
        ("target_rows", 2.0),
    ],
)
@pytest.mark.parametrize("which", ["returned", "file"])
def test_bad_publication_manifest(tmp_path, field, value, which):
    response = published(tmp_path)
    if which == "returned":
        response.manifest[field] = value
    else:
        manifest = json.loads(response.manifest_path.read_text())
        manifest[field] = value
        response.manifest_path.write_text(json.dumps(manifest))
    with pytest.raises((ValueError, TypeError)):
        support.verify_outputs(response, Ready(), 2026, 5)


@pytest.mark.parametrize("name", ["manifest", "predictions", "artifact"])
def test_missing_output(tmp_path, name):
    response = published(tmp_path)
    getattr(response, f"{name}_path").unlink()
    with pytest.raises(ValueError, match="Missing"):
        support.verify_outputs(response, Ready(), 2026, 5)


@pytest.mark.parametrize(
    "rows",
    [
        [(10, 1)],
        [(11, 1), (10, 2)],
        [(10, 1), (10, 2)],
        [(10, "nan"), (11, 2)],
        [(10, "inf"), (11, 2)],
        [(10, "invalid"), (11, 2)],
    ],
)
def test_invalid_csv(tmp_path, rows):
    response = published(tmp_path)
    with response.predictions_path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["game_id", "predicted_home_margin"])
        writer.writerows(rows)
    with pytest.raises(ValueError):
        support.verify_outputs(response, Ready(), 2026, 5)


def test_verification_normalizes_timestamp_and_never_loads_binary(tmp_path):
    response = published(tmp_path)
    response.manifest["training_cutoff_at"] = "2026-10-08T19:15:00-05:00"
    # CUT here is midnight, so use an equivalent explicit UTC offset.
    response.manifest["training_cutoff_at"] = "2026-10-08T19:00:00-05:00"
    response.manifest_path.write_text(json.dumps(response.manifest))
    report = support.verify_outputs(response, Ready(), 2026, 5)
    assert report.prediction_count == 2 and len(report.hashes) == 3


def test_atomic_evidence_and_nan_rejection(tmp_path, monkeypatch):
    calls = []
    original = support.os.replace

    def replace(source, target):
        assert Path(source).is_file()
        assert not Path(target).exists()
        json.loads(Path(source).read_text())
        calls.append(target)
        original(source, target)

    monkeypatch.setattr(support.os, "replace", replace)
    record = dict(season=2026, target_week=5, mode="prepare")
    path = support.write_evidence(record, tmp_path)
    assert calls == [path]
    assert json.loads(path.read_text()) == record
    with pytest.raises(ValueError):
        support.write_evidence(record | {"bad": float("nan")}, tmp_path)
    assert len(list(path.parent.iterdir())) == 1


def test_readonly_git_commands(monkeypatch):
    calls = []

    def execute(args, **kwargs):
        calls.append(args)
        tail = args[3:]
        responses = {
            ("branch", "--show-current"): "main\n",
            ("rev-parse", "main"): "abc\n",
            ("rev-parse", "origin/main"): "abc\n",
            ("status", "--porcelain", "--untracked-files=all"): "",
        }
        assert kwargs["check"] and kwargs["capture_output"]
        return SimpleNamespace(stdout=responses[tuple(tail)])

    monkeypatch.setattr(support.subprocess, "run", execute)
    assert support.repository_state() == support.RepositoryState("main", "abc", "abc", True)
    assert len(calls) == 4
