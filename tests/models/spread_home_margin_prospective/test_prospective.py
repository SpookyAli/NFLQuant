"""Offline prospective cutoff, artifact, snapshot, and CLI contracts."""

import csv
import importlib.util
import json
import sys
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.spread_home_margin import prospective as p
from nfl_quant.models.spread_home_margin.artifact import load_artifact, validate_artifact
from nfl_quant.models.spread_home_margin.dataset import DATA_FIELDS

CUTOFF = datetime(2026, 9, 24, tzinfo=UTC)


def row(i, *, target=False, **changes):
    result = {f: float(i % 5) for f in MODEL_FEATURE_COLUMNS}
    result.update(
        game_id=i,
        season=2026,
        week=4 if target else 3,
        kickoff_at=CUTOFF if target else CUTOFF - timedelta(days=i),
        home_team_id=1,
        away_team_id=2,
        matrix_version="game_matrix_v1",
        game_status="scheduled" if target else "final",
        season_phase="regular",
        source_fingerprint=f"{i:064x}",
    )
    if not target:
        result["target_home_margin"] = float(i % 7)
    result.update(changes)
    return result


def run(tmp_path, training=None, targets=None, **kw):
    return p.run_from_rows(
        [row(1), row(2)] if training is None else training,
        [row(10, target=True)] if targets is None else targets,
        season=2026,
        week=4,
        cutoff=CUTOFF,
        output_dir=tmp_path / "outputs",
        artifact_dir=tmp_path / "artifacts",
        **kw,
    )


def test_round_trip_provenance_order_and_unlabeled_targets(tmp_path):
    training = [row(1, kickoff_at=CUTOFF - timedelta(microseconds=1)), row(2, season=2025)]
    targets = [
        row(12, target=True, kickoff_at=CUTOFF + timedelta(days=1)),
        row(11, target=True),
        row(10, target=True),
    ]
    saved = deepcopy((training, targets))
    result = run(tmp_path, training, targets)
    artifact = load_artifact(result.artifact_path)
    validate_artifact(artifact)
    assert artifact["training_rows"] == 2
    assert artifact["training_seasons"] == [2025, 2026]
    assert artifact["training_cutoff_at"] == CUTOFF.isoformat()
    assert artifact["target_game_ids"] == [10, 11, 12]
    assert artifact["target_rows"] == 3
    assert artifact["target_season"] == 2026 and artifact["target_week"] == 4
    assert artifact["feature_columns"] == tuple(MODEL_FEATURE_COLUMNS)
    assert len(artifact["feature_columns"]) == 120
    assert artifact["fitted_pipeline"].n_features_in_ == 120
    assert artifact["model_version"] == "spread_home_margin_ridge_v1"
    manifest = json.loads(result.manifest_path.read_text())
    assert "fitted_pipeline" not in manifest
    assert set(manifest) == set(artifact) - {"fitted_pipeline"}
    assert manifest["training_data_fingerprint"] == artifact["training_data_fingerprint"]
    predictions = list(csv.DictReader(result.predictions_path.open()))
    assert [int(r["game_id"]) for r in predictions] == [10, 11, 12]
    assert set(predictions[0]) == set(p.PREDICTION_COLUMNS)
    assert len(predictions) == 3
    assert (training, targets) == saved
    assert "season_2026_week_04" in str(result.artifact_path)
    assert p.DEFAULT_ARTIFACT_DIR == Path("artifacts/spread_home_margin_baseline_v1/prospective")
    first = result.predictions_path.read_bytes()
    assert (
        run(
            tmp_path, list(reversed(training)), list(reversed(targets))
        ).predictions_path.read_bytes()
        == first
    )


@pytest.mark.parametrize("delta", [timedelta(0), timedelta(microseconds=1), timedelta(days=10)])
def test_equal_or_future_final_rejected(tmp_path, delta):
    with pytest.raises(ValueError, match="strictly before"):
        run(tmp_path, training=[row(1, kickoff_at=CUTOFF + delta)])
    assert not (tmp_path / "artifacts").exists()


@pytest.mark.parametrize(
    "kind,changes",
    [
        ("target", {"matrix_version": "game_matrix_v2"}),
        ("target", {"game_status": "final"}),
        ("target", {"kickoff_at": None}),
        ("target", {"kickoff_at": CUTOFF.replace(tzinfo=None)}),
        ("target", {"kickoff_at": CUTOFF - timedelta(microseconds=1)}),
        ("target", {"season": 2025}),
        ("target", {"week": 5}),
        ("training", {"game_status": "scheduled"}),
        ("training", {"target_home_margin": None}),
        ("training", {"matrix_version": "wrong"}),
        ("training", {"target_home_margin": float("nan")}),
    ],
)
def test_malformed_inputs_fail(tmp_path, kind, changes):
    kwargs = (
        {"targets": [row(10, target=True, **changes)]}
        if kind == "target"
        else {"training": [row(1, **changes)]}
    )
    with pytest.raises(ValueError):
        run(tmp_path, **kwargs)


@pytest.mark.parametrize("kind", ["targets", "training"])
def test_duplicate_and_empty_inputs(tmp_path, kind):
    r = row(10 if kind == "targets" else 1, target=kind == "targets")
    for rows in ([], [r, r]):
        with pytest.raises(ValueError):
            run(tmp_path, **{kind: rows})


def test_overlap_and_missing_predictor(tmp_path):
    with pytest.raises(ValueError, match="overlap"):
        run(tmp_path, targets=[row(1, target=True)])
    target = row(10, target=True)
    del target[MODEL_FEATURE_COLUMNS[0]]
    with pytest.raises(ValueError, match="missing logical predictor"):
        run(tmp_path, targets=[target])


@pytest.mark.parametrize("predictions", [[], [1, 2], [float("nan")], [float("inf")]])
def test_prediction_count_and_finiteness_before_output(tmp_path, monkeypatch, predictions):
    monkeypatch.setattr(p, "predict_home_margins", lambda *a: predictions)
    with pytest.raises(ValueError, match="Predictions"):
        run(tmp_path)
    assert not (tmp_path / "artifacts").exists()


def test_snapshot_sql_and_close_before_fit(tmp_path, monkeypatch):
    engine = MagicMock()
    outer = engine.connect.return_value.__enter__.return_value
    conn = outer.execution_options.return_value
    week_rows = [
        row(10, target=True),
        row(
            9,
            target=True,
            game_status="final",
            kickoff_at=CUTOFF - timedelta(days=1),
            target_home_margin=3,
        ),
    ]
    training = [row(1, kickoff_at=CUTOFF - timedelta(days=1, microseconds=1))]
    calls = []

    def execute(sql, params=None):
        calls.append((str(sql), params))
        rows = week_rows if sql is p.LOAD_WEEK_SQL else training
        result = MagicMock()
        result.mappings.return_value = [
            {f"c{i}": r.get(f) for i, f in enumerate(DATA_FIELDS)} for r in rows
        ]
        return result

    conn.execute.side_effect = execute
    real_build = p.build_pipeline

    def build():
        engine.connect.return_value.__exit__.assert_called_once()
        conn.begin.return_value.__exit__.assert_called_once()
        return real_build()

    monkeypatch.setattr(p, "build_pipeline", build)
    result = p.run_spread_home_margin_ridge_v1_prospective(
        engine, 2026, 4, output_dir=tmp_path / "out", artifact_dir=tmp_path / "art"
    )
    assert result.manifest["training_cutoff_at"] == (CUTOFF - timedelta(days=1)).isoformat()
    outer.execution_options.assert_called_once_with(isolation_level="REPEATABLE READ")
    conn.begin.assert_called_once()
    assert calls[0][0] == "SET TRANSACTION READ ONLY"
    engine.connect.assert_called_once()
    assert len(calls) == 3
    assert all(sql.startswith("SELECT ") for sql, _ in calls[1:])
    assert "game_status" not in calls[1][0].split("WHERE")[1]
    assert result.manifest["target_game_ids"] == [10]
    assert result.manifest["training_rows"] == 1
    assert calls[2][1]["cutoff"] == CUTOFF - timedelta(days=1)
    sql = calls[2][0]
    assert "m.game_status = 'final'" in sql
    assert "m.target_home_margin IS NOT NULL" in sql
    assert "m.kickoff_at < :cutoff" in sql and "m.season" not in sql.split("WHERE")[1]
    assert "m.matrix_version = :matrix_version" in sql
    assert "ORDER BY m.kickoff_at, m.game_id" in sql
    assert calls[1][1] == dict(matrix_version="game_matrix_v1", season=2026, week=4)


def test_week_cutoff_rejects_empty_and_malformed():
    for rows in ([], [row(10, target=True, kickoff_at=None)], [row(10, target=True)] * 2):
        with pytest.raises(ValueError):
            p.target_week_cutoff(rows, 2026, 4)


def cli():
    path = (
        Path(__file__).resolve().parents[3]
        / "scripts/modeling/run_spread_home_margin_ridge_v1_prospective.py"
    )
    spec = importlib.util.spec_from_file_location("prospective_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cli(tmp_path, monkeypatch, capsys):
    m = cli()
    result = run(tmp_path)
    engine = MagicMock()
    factory = MagicMock(return_value=engine)
    runner = MagicMock(return_value=result)
    monkeypatch.setattr(m, "build_engine", factory)
    monkeypatch.setattr(m, "run_spread_home_margin_ridge_v1_prospective", runner)
    monkeypatch.setattr(sys, "argv", ["run", "--season", "2026", "--week", "4"])
    m.main()
    runner.assert_called_once_with(
        engine, 2026, 4, output_dir=p.DEFAULT_OUTPUT_DIR, artifact_dir=p.DEFAULT_ARTIFACT_DIR
    )
    assert "Training rows: 2" in capsys.readouterr().out
    engine.dispose.assert_called_once()
    runner.side_effect = RuntimeError("failed")
    with pytest.raises(RuntimeError):
        m.main()
    assert engine.dispose.call_count == 2
    monkeypatch.setattr(sys, "argv", ["run"])
    factory.reset_mock()
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 2
    factory.assert_not_called()


@pytest.mark.parametrize("week_rows", [[], [row(10, target=True, game_status="final")]])
def test_empty_or_completed_week_does_not_fit(monkeypatch, week_rows):
    engine = MagicMock()
    outer = engine.connect.return_value.__enter__.return_value
    conn = outer.execution_options.return_value
    result = MagicMock()
    result.mappings.return_value = [
        {f"c{i}": r.get(f) for i, f in enumerate(DATA_FIELDS)} for r in week_rows
    ]
    conn.execute.return_value = result
    build = MagicMock()
    monkeypatch.setattr(p, "build_pipeline", build)
    with pytest.raises(ValueError, match="No .*rows"):
        p.run_spread_home_margin_ridge_v1_prospective(engine, 2026, 4)
    build.assert_not_called()
    engine.connect.return_value.__exit__.assert_called_once()


def test_cli_custom_paths_and_no_tuning(monkeypatch, tmp_path):
    m = cli()
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run",
            "--season",
            "2026",
            "--week",
            "4",
            "--output-dir",
            str(tmp_path / "out"),
            "--artifact-dir",
            str(tmp_path / "art"),
        ],
    )
    args = m.parse_args()
    assert args.output_dir == tmp_path / "out"
    assert args.artifact_dir == tmp_path / "art"
    monkeypatch.setattr(sys, "argv", ["run", "--season", "2026", "--week", "4", "--alpha", "1"])
    with pytest.raises(SystemExit):
        m.parse_args()


def test_target_fingerprint_canonical_order():
    targets = [
        row(12, target=True, kickoff_at=CUTOFF + timedelta(days=1)),
        row(11, target=True),
        row(10, target=True),
    ]
    assert p.target_data_fingerprint(targets) == p.target_data_fingerprint(list(reversed(targets)))


def test_target_fingerprint_tracks_source_changes():
    target = row(10, target=True)
    changed = dict(target, source_fingerprint="a" * 64)
    assert p.target_data_fingerprint([target]) != p.target_data_fingerprint([changed])


def test_target_fingerprint_manifest_matches_artifact(tmp_path):
    targets = [row(10, target=True), row(11, target=True)]
    result = run(tmp_path, targets=targets)
    artifact = load_artifact(result.artifact_path)
    manifest = json.loads(result.manifest_path.read_text())
    assert artifact["target_data_fingerprint"] == manifest["target_data_fingerprint"]
    assert manifest["target_data_fingerprint"] == p.target_data_fingerprint(targets)


@pytest.mark.parametrize("status", ["in_progress", "postponed", "cancelled", "unknown"])
def test_target_week_rejects_unsupported_status(status):
    with pytest.raises(ValueError, match="Unsupported target-week status"):
        p.target_week_cutoff([row(10, target=True, game_status=status)], 2026, 4)


def test_fingerprints_bind_semantics_not_labels_or_persistence(tmp_path):
    targets = [row(10, target=True), row(11, target=True)]
    changed = [dict(r, target_home_margin=999, updated_at=CUTOFF) for r in targets]
    assert p.target_data_fingerprint(targets) == p.target_data_fingerprint(changed)
    assert p.target_data_fingerprint(targets) != p.target_data_fingerprint(targets[:1])
    assert p.target_data_fingerprint(targets) != p.target_data_fingerprint(
        [dict(targets[0], game_id=12), targets[1]]
    )
    first = run(tmp_path, training=[row(1), row(2)])
    fingerprint = first.manifest["training_data_fingerprint"]
    second = run(tmp_path, training=[row(2), row(1)])
    assert second.manifest["training_data_fingerprint"] == fingerprint
    assert fingerprint == p.training_data_fingerprint([row(1), row(2)])


def test_weekly_output_preserves_historical_artifact(tmp_path):
    historical = tmp_path / "artifacts" / "spread_home_margin_ridge_v1.joblib"
    historical.parent.mkdir()
    historical.write_bytes(b"historical sentinel")
    result = run(tmp_path)
    assert historical.read_bytes() == b"historical sentinel"
    assert result.artifact_path == (historical.parent / "season_2026_week_04" / historical.name)
    assert p.DEFAULT_OUTPUT_DIR == Path("outputs/models/spread_home_margin_baseline_v1/prospective")
    predictions = list(csv.DictReader(result.predictions_path.open()))
    assert tuple(predictions[0]) == p.PREDICTION_COLUMNS
    assert predictions[0]["kickoff_at"] == CUTOFF.isoformat()


@pytest.mark.parametrize(
    "season,week", [(True, 4), (2026, True), (2026.0, 4), (2026, "4"), (2017, 4), (2026, -1)]
)
def test_invalid_request(season, week):
    with pytest.raises(ValueError):
        p.normalize_target(season, week)


@pytest.mark.parametrize("kind", ["training", "targets"])
@pytest.mark.parametrize(
    "changes",
    [
        {"kickoff_at": datetime(2026, 1, 1)},
        {"source_fingerprint": None},
        {"game_id": True},
        {MODEL_FEATURE_COLUMNS[0]: float("inf")},
    ],
)
def test_validation_precedes_fit(tmp_path, monkeypatch, kind, changes):
    build = MagicMock()
    monkeypatch.setattr(p, "build_pipeline", build)
    with pytest.raises(ValueError):
        run(
            tmp_path,
            **{kind: [row(10 if kind == "targets" else 1, target=kind == "targets", **changes)]},
        )
    build.assert_not_called()
    assert not (tmp_path / "artifacts").exists()


def test_full_week_cutoff_stays_fixed_when_earliest_target_finishes():
    early = row(10, target=True)
    later = row(11, target=True, kickoff_at=CUTOFF + timedelta(days=3))
    assert p.target_week_cutoff([later, early], 2026, 4) == CUTOFF
    completed = dict(early, game_status="final", target_home_margin=7)
    assert p.target_week_cutoff([later, completed], 2026, 4) == CUTOFF
