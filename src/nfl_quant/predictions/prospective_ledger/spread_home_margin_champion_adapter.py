"""Translate trusted future Champion publications; no joblib loading or timestamp synthesis."""

import csv
import hashlib
import io
import json
from datetime import datetime
from pathlib import Path

from nfl_quant.models.spread_home_margin_elo_v1.definitions import (
    HISTORICAL_ELO_VERSION,
    MATRIX_VERSION,
    MODEL_VERSION,
    PREDICTION_COLUMNS,
    PROSPECTIVE_ELO_VERSION,
    TARGET_NAME,
)
from nfl_quant.models.spread_home_margin_elo_v1.publication import GENERATOR
from nfl_quant.predictions.prospective_ledger.contract import ProspectivePrediction
from nfl_quant.predictions.prospective_ledger.validation import (
    PredictionValidationError,
    utc_datetime,
)

MODEL_NAME = "spread_home_margin_champion"
FEATURE_SET_VERSION = f"{MATRIX_VERSION}+{HISTORICAL_ELO_VERSION}+{PROSPECTIVE_ELO_VERSION}"


def _timestamp(value):
    return utc_datetime(datetime.fromisoformat(value), "publication timestamp")


def _integer(value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise PredictionValidationError("Expected a positive integer in manifest")
    return value


def load_predictions(predictions_path, manifest_path, artifact_path):
    """Hash exact persisted bytes without deserializing joblib. Trust only known model outputs.

    No manual clocks, fallback provenance, artifact mutation, or legacy backfill.
    Artifact/manifest metadata equality is owned by the producing model; checksum
    verification is integrity checking, not authentication of untrusted inputs.
    """
    try:
        prediction_bytes = Path(predictions_path).read_bytes()
        artifact_digest = hashlib.sha256(Path(artifact_path).read_bytes()).hexdigest()
        metadata = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        if not isinstance(metadata, dict):
            raise PredictionValidationError("Manifest must be an object")
        for name, expected in dict(
            model_version=MODEL_VERSION,
            matrix_version=MATRIX_VERSION,
            historical_elo_version=HISTORICAL_ELO_VERSION,
            prospective_elo_version=PROSPECTIVE_ELO_VERSION,
            target_name=TARGET_NAME,
            generator=GENERATOR,
        ).items():
            if metadata[name] != expected:
                raise PredictionValidationError(f"Incompatible Champion {name}")
        if metadata["predictions_sha256"] != hashlib.sha256(prediction_bytes).hexdigest():
            raise PredictionValidationError("Prediction checksum mismatch")
        season, week = _integer(metadata["target_season"]), _integer(metadata["target_week"])
        count = _integer(metadata["target_rows"])
        expected_ids = metadata["target_game_ids"]
        if not isinstance(expected_ids, list):
            raise PredictionValidationError("Target game IDs must be a list")
        for game_id in expected_ids:
            _integer(game_id)
        reader = csv.DictReader(
            io.StringIO(prediction_bytes.decode("utf-8"), newline=""), strict=True
        )
        if tuple(reader.fieldnames or ()) != PREDICTION_COLUMNS:
            raise PredictionValidationError("Unexpected Champion CSV columns")
        rows = list(reader)
        ids = [int(row["game_id"]) for row in rows]
        if not rows or len(rows) != count or ids != expected_ids or len(ids) != len(set(ids)):
            raise PredictionValidationError("Prediction identity/order/count mismatch")
        cutoff = _timestamp(metadata["information_cutoff_at"])
        generated = _timestamp(metadata["prediction_generated_at"])
        records = []
        for row in rows:
            if None in row or any(value is None for value in row.values()):
                raise PredictionValidationError("Malformed CSV row")
            if int(row["season"]) != season or int(row["week"]) != week:
                raise PredictionValidationError("Prediction scope mismatch")
            home, away = int(row["home_team_id"]), int(row["away_team_id"])
            if home <= 0 or away <= 0 or home == away:
                raise PredictionValidationError("Invalid participants")
            records.append(
                ProspectivePrediction(
                    game_id=int(row["game_id"]),
                    model_name=MODEL_NAME,
                    model_version=MODEL_VERSION,
                    feature_set_version=FEATURE_SET_VERSION,
                    target_name=TARGET_NAME,
                    season=season,
                    week=week,
                    kickoff_at=_timestamp(row["kickoff_at"]),
                    information_cutoff_at=cutoff,
                    prediction_generated_at=generated,
                    predicted_value=float(row["predicted_home_margin"]),
                    model_artifact_sha256=artifact_digest,
                    training_fingerprint=metadata["training_data_fingerprint"],
                    target_fingerprint=metadata["target_data_fingerprint"],
                    generator=metadata["generator"],
                )
            )
        if records != sorted(records, key=lambda r: (r.kickoff_at, r.game_id)):
            raise PredictionValidationError("Noncanonical prediction ordering")
        return tuple(records)
    except (OSError, ValueError, TypeError, KeyError, csv.Error) as exc:
        raise PredictionValidationError(f"Invalid Champion publication: {exc}") from exc
