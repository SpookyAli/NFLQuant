"""Validate trusted V2 prospective artifacts and translate into generic candidates."""

import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path

from nfl_quant.models.spread_home_margin_v2.artifact import load_artifact
from nfl_quant.models.spread_home_margin_v2.prospective import PREDICTION_COLUMNS
from nfl_quant.predictions.prospective_ledger.contract import ProspectivePrediction
from nfl_quant.predictions.prospective_ledger.validation import (
    PredictionValidationError,
    utc_datetime,
)


def parse_timestamp(value):
    """Parse ISO 8601 and apply the existing domain's aware UTC contract."""
    try:
        return utc_datetime(datetime.fromisoformat(value), "timestamp")
    except (TypeError, ValueError) as exc:
        raise PredictionValidationError("Expected an aware ISO 8601 timestamp") from exc


def load_predictions(predictions_path, manifest_path, artifact_path, *, information_cutoff_at):
    """Fail the whole run before publication; never substitute training cutoff.

    Joblib input must be trusted. Old outputs missing generation/checksum metadata
    must be regenerated, not assigned a retrospective generation timestamp.
    """
    cutoff = utc_datetime(information_cutoff_at, "information_cutoff_at")
    try:
        predictions_bytes = Path(predictions_path).read_bytes()
        artifact_bytes = Path(artifact_path).read_bytes()
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        artifact = load_artifact(artifact_path)
        metadata = {key: value for key, value in artifact.items() if key != "fitted_pipeline"}
        # JSON normalizes tuples to lists in the emitted manifest.
        if not isinstance(manifest, dict) or {
            key: value for key, value in manifest.items() if key != "predictions_sha256"
        } != json.loads(json.dumps(metadata)):
            raise PredictionValidationError("Manifest/model artifact metadata mismatch")
        if manifest["predictions_sha256"] != hashlib.sha256(predictions_bytes).hexdigest():
            raise PredictionValidationError("Manifest/predictions checksum mismatch")
        reader = csv.DictReader(predictions_bytes.decode("utf-8").splitlines())
        if tuple(reader.fieldnames or ()) != PREDICTION_COLUMNS:
            raise PredictionValidationError("Unexpected prediction CSV columns")
        rows = list(reader)
        ids = [int(row["game_id"]) for row in rows]
        if (
            not rows
            or len(rows) != manifest["target_rows"]
            or ids != manifest["target_game_ids"]
            or len(set(ids)) != len(ids)
        ):
            raise PredictionValidationError("Prediction game identity/count mismatch")
        records = []
        for row in rows:
            if (
                int(row["season"]) != manifest["target_season"]
                or int(row["week"]) != manifest["target_week"]
            ):
                raise PredictionValidationError("Prediction target scope mismatch")
            if (
                int(row["home_team_id"]) <= 0
                or int(row["away_team_id"]) <= 0
                or row["home_team_id"] == row["away_team_id"]
            ):
                raise PredictionValidationError("Invalid prediction participants")
            records.append(
                ProspectivePrediction(
                    game_id=int(row["game_id"]),
                    model_name="spread_home_margin_v2",
                    model_version=manifest["model_version"],
                    feature_set_version=manifest["matchup_feature_version"],
                    target_name=manifest["target_name"],
                    season=int(row["season"]),
                    week=int(row["week"]),
                    kickoff_at=parse_timestamp(row["kickoff_at"]),
                    information_cutoff_at=cutoff,
                    prediction_generated_at=parse_timestamp(manifest["prediction_generated_at"]),
                    predicted_value=float(row["predicted_home_margin"]),
                    model_artifact_sha256=hashlib.sha256(artifact_bytes).hexdigest(),
                    training_fingerprint=manifest["training_data_fingerprint"],
                    target_fingerprint=manifest["target_data_fingerprint"],
                    generator=manifest["generator"],
                )
            )
        if records != sorted(records, key=lambda r: (r.kickoff_at, r.game_id)):
            raise PredictionValidationError("Prediction ordering mismatch")
        return tuple(records)
    except (KeyError, TypeError, ValueError, UnicodeError, csv.Error) as exc:
        raise PredictionValidationError(f"Invalid V2 publication artifacts: {exc}") from exc
