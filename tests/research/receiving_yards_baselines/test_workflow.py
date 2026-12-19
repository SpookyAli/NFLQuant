import json
from dataclasses import replace

import pytest

from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.research.receiving_yards_baselines.definitions import CANDIDATES, key
from nfl_quant.research.receiving_yards_baselines.evaluation import Prediction
from nfl_quant.research.receiving_yards_baselines.workflow import (
    LockedSelection,
    Scores,
    score_test,
    score_validation,
    select_validation,
)


def synthetic_scores(data, fitted, errors):
    records = []
    for c in CANDIDATES:
        values = errors.get(c.identity, 2.0)
        records.append(
            (
                c.identity,
                tuple(
                    Prediction(
                        *key(r),
                        r["label_receiving_yards"]
                        + (values[i] if isinstance(values, list) else values),
                        "NATIVE",
                    )
                    for i, r in enumerate(data.partition("VALIDATION"))
                ),
            )
        )
    return Scores(data.binding, fitted.fingerprint, "VALIDATION", tuple(records))


@pytest.mark.parametrize(
    "errors,winner",
    [
        ({c.identity: 1 for c in CANDIDATES}, "B0"),
        ({"B0": [0, 2, 0, 2], "B1": 1}, "B1"),
        ({c.identity: 0 for c in CANDIDATES if c.family == "B5"}, "B5:0.1"),
        ({c.identity: 0 for c in CANDIDATES if c.family == "B6"}, "B6:1000"),
        ({"B0": 1.00000001, "B1": 1.0}, "B1"),
    ],
)
def test_exact_unrounded_selection_tie_rules(data, fitted, errors, winner):
    lock = select_validation(data, fitted, synthetic_scores(data, fitted, errors))
    assert lock.payload()["winner"] == winner


def test_incomplete_candidate_rejected_from_selection(data, fitted):
    scores = synthetic_scores(data, fitted, {"B0": 0, "B1": 1})
    first = list(scores.predictions[0][1])
    first[0] = Prediction(first[0].game_id, first[0].player_id, None, "UNSUPPORTED", "missing")
    scores = replace(scores, predictions=(("B0", tuple(first)), *scores.predictions[1:]))
    lock = select_validation(data, fitted, scores)
    assert lock.payload()["winner"] == "B1"
    assert lock.payload()["table"][0]["eligible"] is False


def test_no_complete_candidate_blocks_selection(data, fitted):
    scores = synthetic_scores(data, fitted, {})
    scores = replace(
        scores,
        predictions=tuple(
            (
                name,
                tuple(
                    Prediction(p.game_id, p.player_id, None, "UNSUPPORTED", "invalid") for p in ps
                ),
            )
            for name, ps in scores.predictions
        ),
    )
    with pytest.raises(ValueError, match="complete"):
        select_validation(data, fitted, scores)


def test_validation_prediction_missing_keys_rejected(data, fitted):
    scores = synthetic_scores(data, fitted, {})
    scores = replace(
        scores, predictions=(("B0", scores.predictions[0][1][:-1]), *scores.predictions[1:])
    )
    with pytest.raises(ValueError, match="keys"):
        select_validation(data, fitted, scores)


@pytest.mark.parametrize("partition", ["TRAIN", "TEST"])
def test_validation_api_rejects_other_phases(data, fitted, partition):
    with pytest.raises(ValueError):
        score_validation(data, fitted, partition=partition)


def test_test_scores_cannot_select_again(data, fitted):
    lock = select_validation(data, fitted, score_validation(data, fitted))
    test = score_test(data, fitted, lock)
    with pytest.raises(ValueError):
        select_validation(data, fitted, test)


@pytest.mark.parametrize("bad", [None, "a" * 64, {}, LockedSelection("{}")])
def test_no_test_predictions_without_valid_selection(data, fitted, bad):
    with pytest.raises(ValueError):
        score_test(data, fitted, bad)


def test_locked_test_family_configurations_and_unchanged_fit(data, fitted, monkeypatch):
    lock = select_validation(data, fitted, score_validation(data, fitted))
    before = fitted.document()

    def forbidden(*args, **kwargs):
        raise AssertionError("Must never search in final TEST evaluation")

    monkeypatch.setattr(
        "nfl_quant.research.receiving_yards_baselines.workflow.select_validation", forbidden
    )
    final = score_test(data, fitted, LockedSelection(lock.serialized))
    assert len(final.predictions) == 7
    assert {name for name, _ in final.predictions} == set(lock.payload()["family_winners"].values())
    assert len(final.predictions[0][1]) == len(data.partition("TEST"))
    assert final.selection_fingerprint == lock.fingerprint
    assert fitted.document() == before
    assert Scores.restore(final.document()).document() == final.document()


@pytest.mark.parametrize("change", ["winner", "partition", "data", "fit", "policy"])
def test_tampered_selection_binding_rejected(data, fitted, change):
    lock = select_validation(data, fitted, score_validation(data, fitted))
    p = json.loads(lock.serialized)
    if change == "winner":
        p["winner"] = next(c.identity for c in CANDIDATES if c.identity != p["winner"])
    elif change == "partition":
        p["source_partition"] = "TEST"
    elif change == "data":
        p["binding"]["dataset"] = "f" * 64
    elif change == "fit":
        p["fitted_fingerprint"] = "f" * 64
    else:
        p["binding"]["policy"] = "f" * 64
    p["fingerprint"] = build_source_record_hash({k: v for k, v in p.items() if k != "fingerprint"})
    with pytest.raises(ValueError):
        score_test(data, fitted, LockedSelection(json.dumps(p)))


def test_different_fitted_parameters_cannot_reuse_lock(data, fitted):
    lock = select_validation(data, fitted, score_validation(data, fitted))
    with pytest.raises(ValueError):
        score_test(data, replace(fitted, mu=fitted.mu + 1), lock)


def test_score_fingerprint_detects_changed_values(data, fitted):
    scores = json.loads(score_validation(data, fitted).document())
    scores["predictions"][0]["rows"][0]["value"] += 1
    with pytest.raises(ValueError):
        Scores.restore(json.dumps(scores))


def test_training_scores_cannot_be_selection_input(data, fitted):
    scores = synthetic_scores(data, fitted, {})
    with pytest.raises(ValueError):
        replace(scores, partition="TRAIN")


def test_tampered_selection_counts_rejected(data, fitted):
    lock = select_validation(data, fitted, score_validation(data, fitted))
    p = json.loads(lock.serialized)
    p["table"][0]["metrics"]["sample_count"] = True
    p["fingerprint"] = build_source_record_hash({k: v for k, v in p.items() if k != "fingerprint"})
    with pytest.raises(ValueError):
        score_test(data, fitted, LockedSelection(json.dumps(p)))


def test_final_report_blocks_family_without_complete_validation_support(data, fitted):
    scores = synthetic_scores(data, fitted, {})
    ps = tuple(
        Prediction(p.game_id, p.player_id, None, "UNSUPPORTED", "missing")
        for p in scores.predictions[0][1]
    )
    scores = replace(scores, predictions=(("B0", ps), *scores.predictions[1:]))
    lock = select_validation(data, fitted, scores)
    assert lock.payload()["family_winners"]["B0"] is None
    with pytest.raises(ValueError, match="family"):
        score_test(data, fitted, lock)


@pytest.mark.parametrize("kind", ["outer", "record", "values"])
def test_scores_reject_mutable_prediction_collections(data, fitted, kind):
    scores = synthetic_scores(data, fitted, {})
    values = scores.predictions
    if kind == "outer":
        values = list(values)
    elif kind == "record":
        values = (list(values[0]), *values[1:])
    else:
        values = ((values[0][0], list(values[0][1])), *values[1:])
    with pytest.raises(ValueError):
        replace(scores, predictions=values)


def test_selection_requires_immutable_serialized_text():
    with pytest.raises(ValueError):
        LockedSelection({})


def test_selection_validation_fingerprint_must_resolve(data, fitted):
    lock = select_validation(data, fitted, score_validation(data, fitted))
    payload = json.loads(lock.serialized)
    payload["validation_score_fingerprint"] = "a" * 64
    payload["fingerprint"] = build_source_record_hash(
        {k: v for k, v in payload.items() if k != "fingerprint"}
    )
    with pytest.raises(ValueError, match="validation evidence"):
        score_test(data, fitted, LockedSelection(json.dumps(payload)))


@pytest.mark.parametrize("change", ["prediction", "data_binding", "phase"])
def test_selection_checks_linked_validation_evidence_before_test(data, fitted, monkeypatch, change):
    lock = select_validation(data, fitted, score_validation(data, fitted))
    payload = json.loads(lock.serialized)
    scores = json.loads(payload["validation_scores_document"])
    if change == "prediction":
        scores["predictions"][0]["rows"][0]["value"] += 100
    elif change == "data_binding":
        scores["binding"]["dataset"] = "b" * 64
    else:
        scores["partition"] = "TEST"
    scores["fingerprint"] = build_source_record_hash(
        {k: v for k, v in scores.items() if k != "fingerprint"}
    )
    payload["validation_scores_document"] = json.dumps(scores)
    payload["validation_score_fingerprint"] = scores["fingerprint"]
    payload["fingerprint"] = build_source_record_hash(
        {k: v for k, v in payload.items() if k != "fingerprint"}
    )

    def forbidden(*args, **kwargs):
        raise AssertionError("TEST predictions must not start with invalid provenance")

    monkeypatch.setattr("nfl_quant.research.receiving_yards_baselines.workflow._score", forbidden)
    with pytest.raises(ValueError):
        score_test(data, fitted, LockedSelection(json.dumps(payload)))
