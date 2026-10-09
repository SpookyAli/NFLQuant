"""Pure final-target evaluation, frozen ledger compatibility, and finite metrics."""

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime
from math import sqrt

import pytest

from nfl_quant.predictions.prospective_evaluation import (
    EvaluationValidationError,
    actual_home_margin,
    aggregate_evaluations,
    evaluate_prediction,
)
from nfl_quant.predictions.prospective_ledger import ProspectivePrediction
from nfl_quant.predictions.prospective_ledger.repository import StoredPublication


def publication(predicted=7, target="target_home_margin"):
    record = ProspectivePrediction(
        game_id=100,
        model_name="generic",
        model_version="v1",
        feature_set_version="f1",
        target_name=target,
        season=2026,
        week=5,
        kickoff_at=datetime(2026, 10, 9, tzinfo=UTC),
        information_cutoff_at=datetime(2026, 10, 8, 12, tzinfo=UTC),
        prediction_generated_at=datetime(2026, 10, 8, 13, tzinfo=UTC),
        predicted_value=predicted,
        model_artifact_sha256="a" * 64,
        training_fingerprint="training",
        target_fingerprint="targets",
        generator="test",
    )
    return StoredPublication(record.publication_key, record, datetime(2026, 10, 8, 14, tzinfo=UTC))


def evaluate(predicted, actual, target="target_home_margin"):
    return evaluate_prediction(
        publication(predicted, target), actual_value=actual, target_name=target
    )


@pytest.mark.parametrize(
    "predicted,actual,error", [(7, 7, 0), (7, 3, 4), (-2, 3, -5), (-2, -7, 5), (2, 0, 2)]
)
def test_individual_metrics(predicted, actual, error):
    result = evaluate(predicted, actual)
    assert result.prediction_error == error
    assert result.absolute_error == abs(error)
    assert result.squared_error == error**2


def test_identity_preserved_without_reconstructing_key():
    stored = publication()
    # Identity is taken verbatim from the supplied stored contract.
    stored = replace(stored, publication_key="b" * 64)
    result = evaluate_prediction(stored, actual_value=7, target_name=stored.prediction.target_name)
    assert result.publication_key == stored.publication_key
    for name in ("game_id", "model_name", "model_version", "target_name", "predicted_value"):
        assert getattr(result, name) == getattr(stored.prediction, name)


@pytest.mark.parametrize("actual", [float("nan"), float("inf"), -float("inf"), True, "7", None])
def test_invalid_actual(actual):
    with pytest.raises(EvaluationValidationError):
        evaluate(7, actual)


def test_error_overflow_rejected():
    with pytest.raises(EvaluationValidationError):
        evaluate(1e308, -1e308)
    with pytest.raises(EvaluationValidationError):
        evaluate(1e200, 0)


def test_target_mismatch():
    with pytest.raises(EvaluationValidationError, match="target"):
        evaluate_prediction(publication(), actual_value=40, target_name="target_total_points")


def test_unpublished_candidate_rejected():
    with pytest.raises(EvaluationValidationError, match="StoredPublication"):
        evaluate_prediction(
            publication().prediction, actual_value=7, target_name="target_home_margin"
        )


def test_generic_total_target():
    assert evaluate(40, 44, "target_total_points").prediction_error == -4


@pytest.mark.parametrize(
    "home,away,margin", [(27, 20, 7), (17, 24, -7), (20, 20, 0), (0, 0, 0), (1000, 0, 1000)]
)
def test_home_margin(home, away, margin):
    assert actual_home_margin(home, away) == margin


@pytest.mark.parametrize("score", [-1, True, 20.0, float("nan"), float("inf"), "20", None])
@pytest.mark.parametrize("side", ["home", "away"])
def test_invalid_scores(score, side):
    with pytest.raises(EvaluationValidationError):
        actual_home_margin(score if side == "home" else 20, score if side == "away" else 20)


def test_aggregate():
    rows = [evaluate(3, 1), evaluate(-3, -2), evaluate(3, 0)]
    result = aggregate_evaluations(iter(rows))
    assert result.count == 3
    assert result.mae == pytest.approx(2)
    assert result.rmse == pytest.approx(sqrt(14 / 3))
    assert result.bias == pytest.approx(4 / 3)


def test_zero_and_single_batches():
    zero = aggregate_evaluations([evaluate(7, 7), evaluate(-3, -3)])
    assert (zero.count, zero.mae, zero.rmse, zero.bias) == (2, 0, 0, 0)
    single = aggregate_evaluations([evaluate(-2, 3)])
    assert (single.count, single.mae, single.rmse, single.bias) == (1, 5, 5, -5)


def test_empty_and_incompatible_batches():
    with pytest.raises(EvaluationValidationError, match="nonempty"):
        aggregate_evaluations([])
    with pytest.raises(EvaluationValidationError, match="targets"):
        aggregate_evaluations([evaluate(7, 7), evaluate(40, 44, "target_total_points")])
    with pytest.raises(EvaluationValidationError):
        aggregate_evaluations([object()])


def test_immutable_contracts():
    result = evaluate(7, 3)
    metrics = aggregate_evaluations([result])
    with pytest.raises(FrozenInstanceError):
        result.actual_value = 4
    with pytest.raises(FrozenInstanceError):
        metrics.mae = 0
    assert not hasattr(result, "__dict__")


def test_full_precision():
    result = evaluate(1.23456789, 0)
    assert result.predicted_value == 1.23456789
    assert aggregate_evaluations([result]).mae == 1.23456789
