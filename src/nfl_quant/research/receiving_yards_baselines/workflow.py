"""Explicit validation scoring, selection lock, and locked-only final TEST scoring."""

from dataclasses import asdict, dataclass

from nfl_quant.ingestion.hashing import build_source_record_hash, canonical_json
from nfl_quant.ingestion.nflverse.player_stats_contract import integer

from .definitions import (
    CANDIDATES,
    VERSION,
    Binding,
    cohorts,
    fingerprint,
    key,
    signed_document,
    verify_document,
)
from .evaluation import Prediction, metrics
from .models import _predict, verify_fit


@dataclass(frozen=True)
class Scores:
    binding: Binding
    fitted_fingerprint: str
    partition: str
    predictions: tuple
    selection_fingerprint: str | None = None

    def __post_init__(self):
        if not isinstance(self.binding, Binding) or not isinstance(self.predictions, tuple):
            raise ValueError("Scores require immutable typed components")
        if any(
            not isinstance(record, tuple)
            or len(record) != 2
            or not isinstance(record[1], tuple)
            or not all(isinstance(p, Prediction) for p in record[1])
            for record in self.predictions
        ):
            raise ValueError("Prediction records must be immutable tuples")
        fingerprint(self.fitted_fingerprint)
        if self.partition not in ("VALIDATION", "TEST"):
            raise ValueError("Scores can only represent validation or locked TEST")
        names = tuple(name for name, _ in self.predictions)
        approved = tuple(c.identity for c in CANDIDATES)
        if self.partition == "VALIDATION":
            if names != approved or self.selection_fingerprint is not None:
                raise ValueError("Validation candidate/lock mismatch")
        elif (
            len(names) != 7
            or names[:5] != approved[:5]
            or any(name not in approved for name in names)
            or not names[5].startswith("B5:")
            or not names[6].startswith("B6:")
            or self.selection_fingerprint is None
        ):
            raise ValueError("TEST requires one locked configuration per baseline family")
        else:
            fingerprint(self.selection_fingerprint)
        for _, values in self.predictions:
            if len(values) != len({p.key for p in values}):
                raise ValueError("Duplicate prediction key")

    def document(self):
        return signed_document(
            dict(
                kind=VERSION + ":scores",
                binding=asdict(self.binding),
                fitted_fingerprint=self.fitted_fingerprint,
                partition=self.partition,
                predictions=[
                    dict(candidate=n, rows=[asdict(p) for p in ps]) for n, ps in self.predictions
                ],
                selection_fingerprint=self.selection_fingerprint,
            )
        )

    @property
    def fingerprint(self):
        import json

        return json.loads(self.document())["fingerprint"]

    @classmethod
    def restore(cls, document):
        p = verify_document(
            document,
            (
                "kind",
                "binding",
                "fitted_fingerprint",
                "partition",
                "predictions",
                "selection_fingerprint",
            ),
        )
        if p["kind"] != VERSION + ":scores" or any(
            set(v) != {"candidate", "rows"} for v in p["predictions"]
        ):
            raise ValueError("Score artifact schema mismatch")
        try:
            return cls(
                Binding(**p["binding"]),
                p["fitted_fingerprint"],
                p["partition"],
                tuple(
                    (r["candidate"], tuple(Prediction(**v) for v in r["rows"]))
                    for r in p["predictions"]
                ),
                p["selection_fingerprint"],
            )
        except TypeError as exc:
            raise ValueError("Score artifact field mismatch") from exc


def _score(data, fitted, partition, candidates, selection=None):
    verify_fit(data, fitted)
    predictions = []
    for candidate in candidates:
        values = []
        for row in data.partition(partition):
            value, status = _predict(data, fitted, candidate, row)
            values.append(Prediction(*key(row), value, status))
        predictions.append((candidate.identity, tuple(values)))
    return Scores(data.binding, fitted.fingerprint, partition, tuple(predictions), selection)


def score_validation(data, fitted, *, partition="VALIDATION"):
    if partition != "VALIDATION":
        raise ValueError("Use locked score_test for TEST; no training scoring/selection")
    return _score(data, fitted, partition, CANDIDATES)


def _rank(record):
    c = next(c for c in CANDIDATES if c.identity == record["candidate"])
    return (
        record["metrics"]["MAE"],
        record["metrics"]["RMSE"],
        int(c.family[1:]),
        CANDIDATES.index(c),
    )


@dataclass(frozen=True)
class LockedSelection:
    serialized: str

    def __post_init__(self):
        if not isinstance(self.serialized, str):
            raise ValueError("Selection serialization must be immutable text")

    def payload(self):
        p = verify_document(
            self.serialized,
            (
                "kind",
                "binding",
                "fitted_fingerprint",
                "validation_score_fingerprint",
                "validation_scores_document",
                "population_fingerprint",
                "source_partition",
                "table",
                "winner",
                "family_winners",
            ),
        )
        if p["kind"] != VERSION + ":selection" or p["source_partition"] != "VALIDATION":
            raise ValueError("Selection must originate in VALIDATION")
        Binding(**p["binding"])
        for name in (
            "fitted_fingerprint",
            "validation_score_fingerprint",
            "population_fingerprint",
        ):
            fingerprint(p[name])
        linked = Scores.restore(p["validation_scores_document"])
        if (
            linked.partition != "VALIDATION"
            or linked.fingerprint != p["validation_score_fingerprint"]
            or asdict(linked.binding) != p["binding"]
            or linked.fitted_fingerprint != p["fitted_fingerprint"]
        ):
            raise ValueError("Selection validation evidence binding mismatch")
        if [r["candidate"] for r in p["table"]] != [c.identity for c in CANDIDATES]:
            raise ValueError("Selection table configuration mismatch")
        eligible = []
        for row in p["table"]:
            m = row["metrics"]
            if set(m) != set(metrics([], [])):
                raise ValueError("Selection metric schema mismatch")
            for field in (
                "sample_count",
                "scored_count",
                "native_count",
                "fallback_count",
                "unsupported_count",
            ):
                integer(m[field], field, 0, 2**63 - 1)
            if (
                m["scored_count"] != m["native_count"] + m["fallback_count"]
                or m["sample_count"] != m["scored_count"] + m["unsupported_count"]
            ):
                raise ValueError("Selection count accounting mismatch")
            complete = m["sample_count"] > 0 and m["scored_count"] == m["sample_count"]
            if row["eligible"] is not complete:
                raise ValueError("Selection support inconsistency")
            if complete:
                from .definitions import finite

                if finite(m["MAE"]) < 0 or finite(m["RMSE"]) < 0:
                    raise ValueError("Negative selection error")
                eligible.append(row)
        # Validate the stored VALIDATION lock, never search using TEST predictions/outcomes.
        if not eligible or p["winner"] != min(eligible, key=_rank)["candidate"]:
            raise ValueError("Invalid locked winner/tie order")
        if p["family_winners"] != _family_winners(eligible):
            raise ValueError("Invalid locked per-family configuration")
        return p

    @property
    def fingerprint(self):
        import json

        self.payload()
        return json.loads(self.serialized)["fingerprint"]


def _selection_population(data):
    return tuple(r for r in data.partition("VALIDATION") if "B" in cohorts(r))


def _family_winners(eligible):
    result = {}
    for family in (f"B{i}" for i in range(7)):
        group = [r for r in eligible if r["candidate"].split(":")[0] == family]
        result[family] = min(group, key=_rank)["candidate"] if group else None
    return result


def _selection_table(data, scores):
    if scores.partition != "VALIDATION" or scores.binding != data.binding:
        raise ValueError("Selection evidence must be same-data VALIDATION")
    rows = _selection_population(data)
    if not rows:
        raise ValueError("Empty Receiving-Eligible VALIDATION population")
    allowed = {key(r) for r in rows}
    expected_keys = [key(r) for r in data.partition("VALIDATION")]
    table = []
    for name, predictions in scores.predictions:
        if [p.key for p in predictions] != expected_keys:
            raise ValueError("Validation prediction keys/order incomplete")
        m = metrics(rows, tuple(p for p in predictions if p.key in allowed))
        table.append(
            dict(candidate=name, metrics=m, eligible=m["sample_count"] == m["scored_count"])
        )
    return rows, table


def select_validation(data, fitted, scores):
    verify_fit(data, fitted)
    scores = Scores.restore(scores.document())
    if scores.fitted_fingerprint != fitted.fingerprint:
        raise ValueError("Cannot select from differently fitted scores")
    rows, table = _selection_table(data, scores)
    eligible = [r for r in table if r["eligible"]]
    if not eligible:
        raise ValueError("No candidate has complete finite selection support")
    locked = LockedSelection(
        signed_document(
            dict(
                kind=VERSION + ":selection",
                binding=asdict(data.binding),
                fitted_fingerprint=fitted.fingerprint,
                validation_score_fingerprint=scores.fingerprint,
                validation_scores_document=scores.document(),
                population_fingerprint=build_source_record_hash(
                    {"keys": [list(key(r)) for r in rows]}
                ),
                source_partition="VALIDATION",
                table=table,
                winner=min(eligible, key=_rank)["candidate"],
                family_winners=_family_winners(eligible),
            )
        )
    )
    locked.payload()
    return locked


def score_test(data, fitted, selection):
    if not isinstance(selection, LockedSelection):
        raise ValueError("TEST requires a valid locked selection receipt")
    p = selection.payload()
    linked_scores = Scores.restore(p["validation_scores_document"])
    _, linked_table = _selection_table(data, linked_scores)
    if canonical_json(linked_table) != canonical_json(p["table"]):
        raise ValueError("Selection table differs from linked validation evidence")
    if (
        p["binding"] != asdict(data.binding)
        or p["fitted_fingerprint"] != fitted.fingerprint
        or (
            p["population_fingerprint"]
            != build_source_record_hash(
                {"keys": [list(key(r)) for r in _selection_population(data)]}
            )
        )
    ):
        raise ValueError("Selection/data/fitted population mismatch")
    if any(
        row["metrics"]["sample_count"] != len(_selection_population(data)) for row in p["table"]
    ):
        raise ValueError("Selection count differs from bound population")
    if any(value is None for value in p["family_winners"].values()):
        raise ValueError(
            "Cannot final-evaluate a baseline family without complete validation support"
        )
    locked_candidates = tuple(c for c in CANDIDATES if c.identity in p["family_winners"].values())
    return _score(data, fitted, "TEST", locked_candidates, selection.fingerprint)
