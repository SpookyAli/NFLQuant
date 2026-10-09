"""Atomic persistence and real emitted V2 artifact adaptation, entirely offline."""

import hashlib
import importlib.util
import json
import sys
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.spread_home_margin_v2.prospective import run_from_rows
from nfl_quant.predictions.prospective_ledger.publisher import (
    PublicationConflictError,
    publish_batch,
)
from nfl_quant.predictions.prospective_ledger.spread_home_margin_v2_adapter import (
    load_predictions,
    parse_timestamp,
)
from nfl_quant.predictions.prospective_ledger.validation import PredictionValidationError

from .test_contract import candidate
from .test_repository import Connection


class Engine:
    def __init__(self):
        self.connection = Connection()

    @contextmanager
    def begin(self):
        saved = deepcopy(self.connection.rows)
        try:
            yield self.connection
        except BaseException:
            self.connection.rows = saved
            raise


def test_new_and_idempotent_batch():
    engine = Engine()
    records = [candidate(game_id=i) for i in range(1, 17)]
    first = publish_batch(engine, records)
    assert (first.attempted, first.inserted, first.already_published, first.conflicts) == (
        16,
        16,
        0,
        0,
    )
    saved = deepcopy(engine.connection.rows)
    second = publish_batch(engine, records)
    assert (second.attempted, second.inserted, second.already_published, second.conflicts) == (
        16,
        0,
        16,
        0,
    )
    assert engine.connection.rows == saved


def test_conflict_rolls_back_new_rows():
    engine = Engine()
    record = candidate()
    publish_batch(engine, [record])
    saved = deepcopy(engine.connection.rows)
    with pytest.raises(PublicationConflictError) as error:
        publish_batch(engine, [candidate(game_id=101), replace(record, predicted_value=5)])
    assert error.value.result.conflicts == 1
    assert engine.connection.rows == saved


@pytest.fixture
def outputs(tmp_path, monkeypatch):
    from nfl_quant.models.spread_home_margin_v2 import prospective

    generated = datetime(2026, 10, 8, 13, tzinfo=UTC)

    # Patch only generation clock; preserve isinstance(datetime) checks.
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz):
            return generated

    monkeypatch.setattr(prospective, "datetime", FrozenDateTime)

    def row(i, target=False):
        result = {field: float(i) for field in MODEL_FEATURE_COLUMNS}
        result.update(
            game_id=i,
            season=2026,
            week=5 if target else 4,
            kickoff_at=FrozenDateTime(2026, 10, 9 if target else 1, tzinfo=UTC),
            home_team_id=1,
            away_team_id=2,
            matrix_version="game_matrix_v1",
            game_status="scheduled" if target else "final",
            source_fingerprint=str(i),
            target_home_margin=None if target else float(i),
        )
        return result

    return run_from_rows(
        [row(1), row(2)],
        [row(100, True)],
        season=2026,
        week=5,
        cutoff=FrozenDateTime(2026, 10, 9, tzinfo=UTC),
        output_dir=tmp_path / "outputs",
        artifact_dir=tmp_path / "artifacts",
    )


def adapt(outputs, cutoff=datetime(2026, 10, 8, 12, tzinfo=UTC)):
    return load_predictions(
        outputs.predictions_path,
        outputs.manifest_path,
        outputs.artifact_path,
        information_cutoff_at=cutoff,
    )


def test_real_output_mapping(outputs):
    (record,) = adapt(outputs)
    assert record.game_id == 100 and record.season == 2026 and record.week == 5
    assert record.model_version == outputs.manifest["model_version"]
    assert record.feature_set_version == outputs.manifest["matchup_feature_version"]
    assert record.target_name == outputs.manifest["target_name"]
    assert record.training_fingerprint == outputs.manifest["training_data_fingerprint"]
    assert record.target_fingerprint == outputs.manifest["target_data_fingerprint"]
    assert record.generator == outputs.manifest["generator"]
    assert record.prediction_generated_at == parse_timestamp(
        outputs.manifest["prediction_generated_at"]
    )
    assert len(record.model_artifact_sha256) == 64


@pytest.mark.parametrize(
    "cutoff", [datetime(2026, 10, 9, tzinfo=UTC), datetime(2026, 10, 8, 14, tzinfo=UTC)]
)
def test_invalid_cutoff(outputs, cutoff):
    with pytest.raises(PredictionValidationError):
        adapt(outputs, cutoff)


@pytest.mark.parametrize(
    "field",
    [
        "model_version",
        "training_data_fingerprint",
        "target_data_fingerprint",
        "prediction_generated_at",
        "generator",
    ],
)
def test_manifest_mismatch_or_missing_provenance(outputs, field):
    manifest = json.loads(outputs.manifest_path.read_text())
    del manifest[field]
    outputs.manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(PredictionValidationError):
        adapt(outputs)


def test_csv_mismatch(outputs):
    with outputs.predictions_path.open("a") as handle:
        handle.write("corruption")
    with pytest.raises(PredictionValidationError, match="checksum"):
        adapt(outputs)


@pytest.mark.parametrize("old,new", [("100,2026,5", "101,2026,5"), ("100,2026,5", "100,2026,6")])
def test_csv_identity_scope_mismatch(outputs, old, new):
    outputs.predictions_path.write_text(outputs.predictions_path.read_text().replace(old, new))
    manifest = json.loads(outputs.manifest_path.read_text())
    manifest["predictions_sha256"] = hashlib.sha256(
        outputs.predictions_path.read_bytes()
    ).hexdigest()
    outputs.manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(PredictionValidationError):
        adapt(outputs)


def test_invalid_batch_never_opens_transaction():
    class NoDatabase:
        def begin(self):
            raise AssertionError("Validation must happen before opening DB transaction")

    with pytest.raises(PredictionValidationError):
        publish_batch(NoDatabase(), [object()])


def cli():
    path = (
        Path(__file__).resolve().parents[3]
        / "scripts/predictions/publish_prospective_prediction_ledger_v1.py"
    )
    spec = importlib.util.spec_from_file_location("ledger_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cli_naive_cutoff(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "publish",
            "--predictions",
            "p",
            "--manifest",
            "m",
            "--artifact",
            "a",
            "--information-cutoff-at",
            "2026-10-08T12:00:00",
        ],
    )
    with pytest.raises(SystemExit) as error:
        cli().parse_args()
    assert error.value.code == 2


def test_cli_success_idempotence_conflict(outputs, monkeypatch):
    module = cli()
    engine = Engine()
    engine.dispose = lambda: None
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "publish",
            "--predictions",
            str(outputs.predictions_path),
            "--manifest",
            str(outputs.manifest_path),
            "--artifact",
            str(outputs.artifact_path),
            "--information-cutoff-at",
            "2026-10-08T12:00:00+00:00",
        ],
    )
    assert module.main() == 0
    assert module.main() == 0
    next(iter(engine.connection.rows.values()))["predicted_value"] += 1
    assert module.main() == 1
