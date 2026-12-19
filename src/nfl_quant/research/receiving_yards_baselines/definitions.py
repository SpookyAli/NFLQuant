"""Frozen approved DR-10D recipes, input validation and canonical identities."""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from numbers import Real

from nfl_quant.ingestion.hashing import build_source_record_hash, canonical_json
from nfl_quant.ingestion.nflverse.player_stats_contract import integer
from nfl_quant.research.receiving_yards_dataset.definitions import (
    ANALYTICAL_FIELDS,
    AVERAGE_METRICS,
    MODEL_INPUT_FIELDS,
    WINDOW_SIZES,
)

VERSION = "receiving_yards_baselines_v1"
POLICY = "d995d5bac6b84dbc406a9b0cb363e3f9e19be264dc3bd76b948a4f9a8a9bbbe0"
REAL_PARENT = "8793026a6f38f40e26f6fe8259da82f243e95c702183ec91f0fc923c122aaa6a"
REAL_DATASET = "67957d15444f9d3bf6ff56337c3dbfaf472ec48b9d7f393e0261cc80ccfc547d"
TRANSFORMED_FIELDS = (*MODEL_INPUT_FIELDS, *("missing__" + f for f in ANALYTICAL_FIELDS))
EWM_ALPHAS = (0.10, 0.25, 0.50, 0.75)
RIDGE_ALPHAS = (1000.0, 100.0, 10.0, 1.0, 0.1)


def ridge_options():
    return dict(
        fit_intercept=True,
        solver="svd",
        positive=False,
        tol=1e-4,
        max_iter=None,
        copy_X=True,
        random_state=None,
    )


def model_configurations():
    return [
        dict(
            candidate=c.identity,
            family=c.family,
            alpha=c.alpha,
            estimator_options=ridge_options() if c.family == "B6" else None,
            fit_scope="NONCOLD_TRAIN"
            if c.family == "B6"
            else "NONE"
            if c.family == "B0"
            else "FULL_TRAIN"
            if c.family == "B1"
            else "FULL_TRAIN_MU_ONLY",
            fallback="FULL_TRAIN_MU" if c.family not in ("B0", "B1") else None,
            signed_predictions=True,
        )
        for c in CANDIDATES
    ]


def finite(value, name="number"):
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, not bool")
    return float(value)


def fingerprint(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("Expected lowercase SHA-256")
    return value


def timestamp(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Expected aware timestamp")
    return value.astimezone(UTC)


def key(row):
    return tuple(integer(row[f], f, 1, 2**63 - 1) for f in ("game_id", "player_id"))


def feature_values(row):
    """Estimator projections must contain exactly the 51 original fields."""
    if not isinstance(row, Mapping) or set(row) != set(MODEL_INPUT_FIELDS):
        raise ValueError("Expected exact ordered-model input field set")
    n = integer(row["season_games"], "season_games", 0, 2**63 - 1)
    values = []
    for field in MODEL_INPUT_FIELDS:
        window = field.split("_", 1)[0]
        count = n if window == "season" else min(WINDOW_SIZES[window], n)
        if field.endswith("_games"):
            value = integer(row[field], field, 0, 2**63 - 1)
            if value != count:
                raise ValueError("Contradictory history counts")
        else:
            value = row[field]
            is_average = field in {f"{window}_avg_{m}" for m in AVERAGE_METRICS}
            if count == 0 and value is not None:
                raise ValueError("Empty history must have null analytics")
            if count and is_average and value is None:
                raise ValueError("Nonempty history cannot have missing average")
            value = finite(value, field) if value is not None else None
            if (
                value is not None
                and value < 0
                and ((is_average and "yards" not in field) or field.endswith("_catch_rate"))
            ):
                raise ValueError("Negative count average or catch rate")
        values.append(value)
    return tuple(values)


def cohorts(row):
    """Only two historical fields are read; outcomes/positions never affect eligibility."""
    n = integer(row["season_games"], "season_games", 0, 2**63 - 1)
    value = row["season_avg_targets"]
    if (n == 0) != (value is None):
        raise ValueError("Historical target average contradicts coverage")
    if value is not None and finite(value) < 0:
        raise ValueError("Negative mean target count")
    return ("A",) + (("B",) if n and value > 0 else ()) + (("C",) if n >= 3 and value >= 2 else ())


def cold_group(row):
    n = integer(row["season_games"], "season_games", 0, 2**63 - 1)
    return "0" if n == 0 else "1-2" if n <= 2 else "3-4" if n <= 4 else "5+"


@dataclass(frozen=True)
class Candidate:
    family: str
    alpha: float | None = None

    @property
    def identity(self):
        return self.family if self.alpha is None else f"{self.family}:{self.alpha:g}"


CANDIDATES = (
    *(Candidate(f"B{i}") for i in range(5)),
    *(Candidate("B5", alpha) for alpha in EWM_ALPHAS),
    *(Candidate("B6", alpha) for alpha in RIDGE_ALPHAS),
)


@dataclass(frozen=True)
class Binding:
    dataset: str
    parent: str
    scope: str
    policy: str = POLICY

    def __post_init__(self):
        for value in (self.dataset, self.parent, self.policy):
            fingerprint(value)
        if self.policy != POLICY or self.scope not in ("REAL", "SYNTHETIC"):
            raise ValueError("Unapproved policy or scope")
        if self.scope == "REAL" and (self.dataset, self.parent) != (REAL_DATASET, REAL_PARENT):
            raise ValueError("Real input differs from approved population")
        if self.scope == "SYNTHETIC" and (
            self.dataset == REAL_DATASET or self.parent == REAL_PARENT
        ):
            raise ValueError("Real evidence cannot be relabeled synthetic")


def signed_document(payload):
    """Content identity only, not a signature or operational authorization."""
    return canonical_json({**payload, "fingerprint": build_source_record_hash(payload)})


def verify_document(document, fields):
    import json

    value = json.loads(document)
    if not isinstance(value, dict) or set(value) != {*fields, "fingerprint"}:
        raise ValueError("Artifact schema mismatch")
    expected = value.pop("fingerprint")
    if build_source_record_hash(value) != expected:
        raise ValueError("Artifact fingerprint mismatch")
    return value
