"""Champion validation, generic immutable publication, and evaluation compatibility."""

import csv
import hashlib
import importlib.util
import io
import json
import sys
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from nfl_quant.predictions.prospective_evaluation import evaluate_prediction
from nfl_quant.predictions.prospective_ledger import repository
from nfl_quant.predictions.prospective_ledger import spread_home_margin_champion_adapter as a
from nfl_quant.predictions.prospective_ledger.publisher import (
    PublicationConflictError,
    publish_batch,
)

from .test_publisher import Engine


@pytest.fixture
def files(tmp_path):
    rows = [
        dict(
            game_id=i,
            season=2027,
            week=1,
            kickoff_at="2027-09-10T00:00:00+00:00",
            home_team_id=1,
            away_team_id=2,
            predicted_home_margin=3.25,
        )
        for i in (10, 11)
    ]
    manifest = dict(
        model_version=a.MODEL_VERSION,
        matrix_version=a.MATRIX_VERSION,
        historical_elo_version=a.HISTORICAL_ELO_VERSION,
        prospective_elo_version=a.PROSPECTIVE_ELO_VERSION,
        target_name=a.TARGET_NAME,
        generator=a.GENERATOR,
        target_season=2027,
        target_week=1,
        target_rows=2,
        target_game_ids=[10, 11],
        training_data_fingerprint="training",
        target_data_fingerprint="targets",
        information_cutoff_at="2027-09-09T12:00:00+00:00",
        prediction_generated_at="2027-09-09T13:00:00+00:00",
    )
    paths = [tmp_path / name for name in ("predictions.csv", "manifest.json", "artifact.joblib")]
    paths[2].write_bytes(b"opaque trusted model bytes: adapter must not deserialize")

    def write():
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=a.PREDICTION_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
        paths[0].write_bytes(buffer.getvalue().encode())
        manifest["predictions_sha256"] = hashlib.sha256(paths[0].read_bytes()).hexdigest()
        paths[1].write_text(json.dumps(manifest), encoding="utf-8")

    write()
    return paths, manifest, rows, write


def test_valid_no_joblib_load(files, monkeypatch):
    import joblib

    monkeypatch.setattr(
        joblib, "load", MagicMock(side_effect=AssertionError("Must not deserialize"))
    )
    paths, manifest, rows, write = files
    records = a.load_predictions(*paths)
    assert [r.game_id for r in records] == [10, 11]
    assert records[0].model_name == "spread_home_margin_champion"
    assert records[0].feature_set_version == a.FEATURE_SET_VERSION
    assert records[0].model_artifact_sha256 == hashlib.sha256(paths[2].read_bytes()).hexdigest()
    assert records[0].predicted_value == 3.25


@pytest.mark.parametrize(
    "field",
    [
        "information_cutoff_at",
        "prediction_generated_at",
        "generator",
        "training_data_fingerprint",
        "target_data_fingerprint",
        "predictions_sha256",
        "target_rows",
    ],
)
def test_missing_metadata(files, field):
    paths, manifest, rows, write = files
    write()
    del manifest[field]
    paths[1].write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        a.load_predictions(*paths)


@pytest.mark.parametrize(
    "field",
    [
        "model_version",
        "matrix_version",
        "historical_elo_version",
        "prospective_elo_version",
        "generator",
        "target_name",
    ],
)
def test_wrong_identity(files, field):
    paths, manifest, rows, write = files
    manifest[field] = "wrong"
    write()
    with pytest.raises(ValueError):
        a.load_predictions(*paths)


@pytest.mark.parametrize(
    "mutation",
    [
        "order",
        "duplicate",
        "count",
        "season",
        "week",
        "home",
        "same",
        "nan",
        "inf",
        "cutoff",
        "generated",
        "naive",
        "empty",
    ],
)
def test_invalid_payload(files, mutation):
    paths, m, rows, write = files
    if mutation == "order":
        rows.reverse()
    elif mutation == "duplicate":
        rows[1]["game_id"] = 10
    elif mutation == "count":
        m["target_rows"] = 3
    elif mutation == "season":
        rows[0]["season"] = 2026
    elif mutation == "week":
        rows[0]["week"] = 2
    elif mutation == "home":
        rows[0]["home_team_id"] = 0
    elif mutation == "same":
        rows[0]["away_team_id"] = 1
    elif mutation in ("nan", "inf"):
        rows[0]["predicted_home_margin"] = mutation
    elif mutation == "cutoff":
        m["information_cutoff_at"] = "2027-09-09T14:00:00+00:00"
    elif mutation == "generated":
        m["prediction_generated_at"] = "2027-09-11T00:00:00+00:00"
    elif mutation == "naive":
        m["prediction_generated_at"] = "2027-09-09T13:00:00"
    elif mutation == "empty":
        rows.clear()
    write()
    with pytest.raises(ValueError):
        a.load_predictions(*paths)


@pytest.mark.parametrize("which", [0, 1, 2])
def test_missing_file(files, which):
    paths, *_ = files
    paths[which].unlink()
    with pytest.raises(ValueError):
        a.load_predictions(*paths)


@pytest.mark.parametrize("columns", [False, True])
def test_bytes_or_columns(files, columns):
    paths, m, rows, write = files
    paths[0].write_bytes(paths[0].read_bytes().replace(b"game_id", b"bad_col"))
    if columns:
        m["predictions_sha256"] = hashlib.sha256(paths[0].read_bytes()).hexdigest()
        paths[1].write_text(json.dumps(m))
    with pytest.raises(ValueError):
        a.load_predictions(*paths)


def test_ledger_atomic_and_evaluation(files):
    paths, *_ = files
    records = a.load_predictions(*paths)
    engine = Engine()
    assert publish_batch(engine, records).inserted == 2
    assert publish_batch(engine, records).already_published == 2
    stored = repository.get_publication(engine.connection, records[0].publication_key)
    assert (
        evaluate_prediction(stored, actual_value=7, target_name=a.TARGET_NAME).prediction_error
        == -3.75
    )
    saved = deepcopy(engine.connection.rows)
    with pytest.raises(PublicationConflictError):
        publish_batch(
            engine, [replace(records[1], game_id=99), replace(records[0], predicted_value=4)]
        )
    assert engine.connection.rows == saved
    assert all(
        "UPDATE" not in str(sql) and "DELETE" not in str(sql) for sql, _ in engine.connection.calls
    )


def test_cli(files, monkeypatch):
    path = (
        Path(__file__).resolve().parents[3]
        / "scripts/predictions/publish_spread_home_margin_champion_ledger_v1.py"
    )
    spec = importlib.util.spec_from_file_location("champion_ledger_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    paths, *_ = files
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "publish",
            "--predictions",
            str(paths[0]),
            "--manifest",
            str(paths[1]),
            "--artifact",
            str(paths[2]),
        ],
    )
    engine = Engine()
    engine.dispose = lambda: None
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    assert module.main() == 0
    assert module.main() == 0
    next(iter(engine.connection.rows.values()))["predicted_value"] = 9
    assert module.main() == 1
    paths[0].write_bytes(b"bad")
    assert module.main() == 1
