"""TRAIN fitting and immutable JSON artifacts. No executable pickle artifacts."""

import math
import platform
from dataclasses import asdict, dataclass
from importlib.metadata import version
from pathlib import Path

import numpy as np
from sklearn.linear_model import Ridge

from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.research.receiving_yards_dataset.definitions import MODEL_INPUT_FIELDS

from .definitions import (
    CANDIDATES,
    RIDGE_ALPHAS,
    TRANSFORMED_FIELDS,
    VERSION,
    Binding,
    fingerprint,
    finite,
    key,
    model_configurations,
    ridge_options,
    signed_document,
    verify_document,
)
from .preprocessing import Transform


def runtime_identity():
    from hashlib import sha256

    return dict(
        version=VERSION,
        python=platform.python_version(),
        system=platform.system(),
        machine=platform.machine(),
        packages={n: version(n) for n in ("numpy", "scipy", "scikit-learn")},
        source={
            p.name: sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(__file__).parent.glob("*.py"))
        },
    )


@dataclass(frozen=True)
class RidgeParameters:
    alpha: float
    coefficients: tuple
    intercept: float

    def __post_init__(self):
        if type(self.alpha) is not float or self.alpha not in RIDGE_ALPHAS:
            raise ValueError("Unapproved Ridge alpha")
        if not isinstance(self.coefficients, tuple) or len(self.coefficients) != 99:
            raise ValueError("Ridge width mismatch")
        for value in (*self.coefficients, self.intercept):
            finite(value)


@dataclass(frozen=True)
class Fitted:
    binding: Binding
    mu: float
    transform: Transform
    ridge: tuple
    training_fingerprint: str
    runtime_json: str

    def __post_init__(self):
        if (
            not isinstance(self.binding, Binding)
            or not isinstance(self.transform, Transform)
            or not isinstance(self.ridge, tuple)
            or not all(isinstance(r, RidgeParameters) for r in self.ridge)
            or not isinstance(self.runtime_json, str)
        ):
            raise ValueError("Fitted state must have immutable typed components")
        finite(self.mu)
        fingerprint(self.training_fingerprint)
        if tuple(r.alpha for r in self.ridge) != RIDGE_ALPHAS:
            raise ValueError("Fitted candidate set mismatch")

    def document(self):
        import json

        return signed_document(
            dict(
                kind=VERSION + ":fitted",
                binding=asdict(self.binding),
                mu=self.mu,
                transform=asdict(self.transform),
                ridge=[asdict(r) for r in self.ridge],
                training_fingerprint=self.training_fingerprint,
                runtime=json.loads(self.runtime_json),
                input_fields=list(MODEL_INPUT_FIELDS),
                transformed_fields=list(TRANSFORMED_FIELDS),
                candidates=[c.identity for c in CANDIDATES],
                model_configurations=model_configurations(),
            )
        )

    @property
    def fingerprint(self):
        import json

        return json.loads(self.document())["fingerprint"]

    @classmethod
    def restore(cls, document):
        from nfl_quant.ingestion.hashing import canonical_json

        p = verify_document(
            document,
            (
                "kind",
                "binding",
                "mu",
                "transform",
                "ridge",
                "training_fingerprint",
                "runtime",
                "input_fields",
                "transformed_fields",
                "candidates",
                "model_configurations",
            ),
        )
        if (
            p["kind"] != VERSION + ":fitted"
            or p["runtime"] != runtime_identity()
            or p["input_fields"] != list(MODEL_INPUT_FIELDS)
            or p["transformed_fields"] != list(TRANSFORMED_FIELDS)
            or p["candidates"] != [c.identity for c in CANDIDATES]
            or canonical_json(p["model_configurations"]) != canonical_json(model_configurations())
            or set(p["transform"]) != {"medians", "means", "scales", "nonmissing_counts"}
        ):
            raise ValueError("Fitted artifact environment/schema/configuration mismatch")
        transform = Transform(**{k: tuple(v) for k, v in p["transform"].items()})
        ridge = []
        for row in p["ridge"]:
            if set(row) != {"alpha", "coefficients", "intercept"}:
                raise ValueError("Ridge parameter schema")
            ridge.append(
                RidgeParameters(row["alpha"], tuple(row["coefficients"]), row["intercept"])
            )
        return cls(
            Binding(**p["binding"]),
            p["mu"],
            transform,
            tuple(ridge),
            p["training_fingerprint"],
            canonical_json(p["runtime"]),
        )


def fit_training(data, *, partition="TRAIN"):
    """The only fitting phase; never mixes holdout rows into a fitted parameter."""
    from nfl_quant.ingestion.hashing import canonical_json

    if partition != "TRAIN":
        raise ValueError("Fitting on holdout partitions is forbidden")
    training = data.partition("TRAIN")
    warm = tuple(r for r in training if r["season_games"] >= 1)
    if not training or not warm:
        raise ValueError("Missing full or noncold TRAIN fitting population")
    mu = math.fsum(r["label_receiving_yards"] for r in training) / len(training)
    projections = [{f: r[f] for f in MODEL_INPUT_FIELDS} for r in warm]
    transform = Transform.fit(projections, partition="TRAIN")
    x = transform.apply(projections)
    y = np.asarray([r["label_receiving_yards"] for r in warm], dtype=float)
    parameters = []
    for alpha in RIDGE_ALPHAS:
        estimator = Ridge(alpha=alpha, **ridge_options())
        estimator.fit(x, y)
        parameters.append(
            RidgeParameters(alpha, tuple(map(float, estimator.coef_)), float(estimator.intercept_))
        )
    return Fitted(
        data.binding,
        mu,
        transform,
        tuple(parameters),
        build_source_record_hash({"rows": [dict(r) for r in training]}),
        canonical_json(runtime_identity()),
    )


def verify_fit(data, fitted):
    restored = Fitted.restore(fitted.document())
    if (
        restored.binding != data.binding
        or restored.training_fingerprint
        != build_source_record_hash({"rows": [dict(r) for r in data.partition("TRAIN")]})
    ):
        raise ValueError("Fitted artifact bound to different data/training rows")


def _predict(data, fitted, candidate, row):
    """Internal arithmetic; public phase APIs enforce TEST locking."""
    n = row["season_games"]
    family = candidate.family
    if family == "B0":
        return 0.0, "NATIVE"
    if family == "B1":
        return fitted.mu, "NATIVE"
    if n == 0:
        return fitted.mu, "FALLBACK"
    if family in ("B2", "B3", "B4"):
        window = {"B2": "season", "B3": "l3", "B4": "l5"}[family]
        return finite(row[window + "_avg_receiving_yards"]), "NATIVE"
    if family == "B5":
        history = row["history_lineage"]["season"]
        # Data validation already requires exact ordered complete earlier history,
        # including source/run/hash/maturity matching; never infer EWM from aggregates.
        yards = [data.parents[key(ref)]["receiving_yards"] for ref in history]
        weights = [(1 - candidate.alpha) ** age for age in range(len(yards) - 1, -1, -1)]
        return math.fsum(w * y for w, y in zip(weights, yards, strict=True)) / math.fsum(
            weights
        ), "NATIVE"
    if family == "B6":
        x = fitted.transform.apply([{f: row[f] for f in MODEL_INPUT_FIELDS}])[0]
        parameters = next(p for p in fitted.ridge if p.alpha == candidate.alpha)
        return finite(float(x @ parameters.coefficients + parameters.intercept)), "NATIVE"
    raise ValueError("Unapproved candidate")
