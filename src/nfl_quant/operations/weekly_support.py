"""Read-only repository checks, publication verification, and atomic evidence files."""

import csv
import hashlib
import json
import math
import os
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

from nfl_quant.features.team_game_elo_context.definitions import (
    VERSION as HISTORICAL_ELO_VERSION,
)
from nfl_quant.features.team_game_elo_prospective.definitions import (
    VERSION as PROSPECTIVE_ELO_VERSION,
)
from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
)
from nfl_quant.models.spread_home_margin_champion.definitions import (
    ACTIVE_MODEL_VERSION,
)
from nfl_quant.models.spread_home_margin_elo_v1.dataset import instant, integer


@dataclass(frozen=True, slots=True)
class RepositoryState:
    branch: str
    commit: str
    origin_main_commit: str
    working_tree_clean: bool


def repository_state():
    """Inspect the repository containing this installed source checkout; never mutate it."""
    root = Path(__file__).resolve().parents[3]

    def git(*args):
        return subprocess.run(
            ["git", "-c", f"safe.directory={root.as_posix()}", *args],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    branch = git("branch", "--show-current")
    commit = git("rev-parse", "main")
    origin = git("rev-parse", "origin/main")
    clean = not git("status", "--porcelain", "--untracked-files=all")
    return RepositoryState(branch, commit, origin, clean)


@dataclass(frozen=True, slots=True)
class OutputVerification:
    manifest_path: str
    predictions_path: str
    artifact_path: str
    prediction_count: int
    hashes: tuple[tuple[str, str], ...]


def _timestamp(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return instant(value)


def verify_outputs(result, readiness, season, week):
    """Verify metadata and CSV without loading model binaries."""
    paths = {
        name: Path(getattr(result, f"{name}_path"))
        for name in ("manifest", "predictions", "artifact")
    }
    if not all(path.is_file() for path in paths.values()):
        raise ValueError("Missing publication file")
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    expected = dict(
        model_version=ACTIVE_MODEL_VERSION,
        matrix_version=GAME_MODEL_MATRIX_VERSION,
        historical_elo_version=HISTORICAL_ELO_VERSION,
        prospective_elo_version=PROSPECTIVE_ELO_VERSION,
        target_season=season,
        target_week=week,
        target_rows=readiness.scheduled_targets,
        training_rows=readiness.training_games,
    )
    for candidate in (result.manifest, manifest):
        if not isinstance(candidate, Mapping):
            raise ValueError("Manifest must be a mapping")
        for key, value in expected.items():
            if candidate.get(key) != value:
                raise ValueError(f"Publication mismatch: {key}")
        for key in ("target_season", "target_week", "target_rows", "training_rows"):
            integer(candidate.get(key), key, 1)
        if _timestamp(candidate.get("training_cutoff_at")) != _timestamp(readiness.cutoff_at):
            raise ValueError("Publication cutoff mismatch")
        ids = candidate.get("target_game_ids")
        if not isinstance(ids, list) or len(ids) != candidate["target_rows"]:
            raise ValueError("Invalid manifest target IDs")
        for gid in ids:
            integer(gid, "target_game_id", 1)
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate manifest target IDs")
    if result.manifest["target_game_ids"] != manifest["target_game_ids"]:
        raise ValueError("Returned/file manifest target IDs mismatch")
    with paths["predictions"].open(newline="", encoding="utf-8") as handle:
        predictions = list(csv.DictReader(handle))
    ids = [int(row["game_id"]) for row in predictions]
    if len(predictions) != manifest["target_rows"] or len(set(ids)) != len(ids):
        raise ValueError("Invalid prediction count or duplicate IDs")
    if ids != manifest["target_game_ids"]:
        raise ValueError("Prediction order mismatch")
    if not all(math.isfinite(float(row["predicted_home_margin"])) for row in predictions):
        raise ValueError("Predictions must be finite numeric")
    hashes = []
    for name, path in paths.items():
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        hashes.append((name, digest.hexdigest().upper()))
    return OutputVerification(
        *(str(paths[n]) for n in ("manifest", "predictions", "artifact")),
        len(predictions),
        tuple(hashes),
    )


def json_safe(value):
    """Serialize reports, never arbitrary objects or model pipelines."""
    if is_dataclass(value) and not isinstance(value, type):
        result = {field.name: json_safe(getattr(value, field.name)) for field in fields(value)}
        for name in ("violation_count", "ready"):
            if hasattr(type(value), name):
                result[name] = json_safe(getattr(value, name))
        return result
    if isinstance(value, Mapping):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_safe(v) for v in value]
    if isinstance(value, datetime):
        return instant(value).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    raise TypeError("Unsupported evidence value")


def write_evidence(evidence, root):
    """Create a unique UTF-8 record with atomic replacement inside its target directory."""
    directory = Path(root) / f"season_{evidence['season']}_week_{evidence['target_week']:02d}"
    content = json.dumps(json_safe(evidence), indent=2, sort_keys=True, allow_nan=False) + "\n"
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    destination = directory / f"{stamp}_{uuid4().hex}_{evidence['mode']}.json"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=directory, delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return destination
