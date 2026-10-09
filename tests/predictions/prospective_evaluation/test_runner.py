"""Operational scope, snapshot, eligibility counts, metrics, and CLI exits."""

import importlib.util
import sys
from dataclasses import FrozenInstanceError, replace
from datetime import timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import SQLAlchemyError
from test_domain import publication

from nfl_quant.predictions.prospective_evaluation import runner as r
from nfl_quant.predictions.prospective_evaluation import source as s


def scope():
    return r.EvaluationScope("generic", "v1", 2026, 5, "target_home_margin")


def run(monkeypatch, candidates):
    engine = MagicMock()
    c = engine.connect.return_value.__enter__.return_value
    c.execution_options.return_value = c

    def load(connection, **filters):
        assert connection is c
        assert filters == {
            "model_name": "generic",
            "model_version": "v1",
            "season": 2026,
            "week": 5,
            "target_name": "target_home_margin",
        }
        return candidates

    monkeypatch.setattr(s, "load_candidates", load)
    result = r.run_evaluation(engine, scope())
    c.execution_options.assert_called_once_with(isolation_level="REPEATABLE READ")
    c.begin.assert_called_once()
    assert str(c.execute.call_args.args[0]) == "SET TRANSACTION READ ONLY"
    engine.connect.return_value.__exit__.assert_called_once()
    return result


def test_multiple_publications_order_and_metrics(monkeypatch):
    a = publication(predicted=3)
    prediction = replace(
        a.prediction,
        predicted_value=7,
        information_cutoff_at=a.prediction.information_cutoff_at + timedelta(minutes=1),
    )
    b = replace(a, prediction=prediction, publication_key=prediction.publication_key)
    candidates = [
        s.EvaluationCandidate(b, s.EligibilityStatus.EVALUABLE, 5),
        s.EvaluationCandidate(a, s.EligibilityStatus.EVALUABLE, 5),
    ]
    first = run(monkeypatch, candidates)
    second = run(monkeypatch, list(reversed(candidates)))
    assert first == second
    assert [e.publication_key for e in first.evaluations] == [a.publication_key, b.publication_key]
    assert (first.metrics.count, first.metrics.mae, first.metrics.rmse, first.metrics.bias) == (
        2,
        2,
        2,
        0,
    )
    with pytest.raises(FrozenInstanceError):
        first.total_publications = 0


def test_mixed_counts(monkeypatch):
    candidates = [
        s.EvaluationCandidate(
            publication(), status, 3 if status == s.EligibilityStatus.EVALUABLE else None
        )
        for status in s.EligibilityStatus
    ]
    result = run(monkeypatch, candidates)
    assert result.total_publications == 5
    assert (
        result.evaluable_count,
        result.not_final_yet_count,
        result.not_prospectively_published_count,
        result.unsupported_target_count,
        result.invalid_final_result_count,
    ) == (1, 1, 1, 1, 1)
    assert result.metrics.mae == 4


@pytest.mark.parametrize("empty", [False, True])
def test_no_metrics(monkeypatch, empty):
    candidates = (
        [] if empty else [s.EvaluationCandidate(publication(), s.EligibilityStatus.NOT_FINAL_YET)]
    )
    result = run(monkeypatch, candidates)
    assert result.metrics is None and not result.evaluations


def cli():
    path = (
        Path(__file__).resolve().parents[3] / "scripts/predictions/run_prospective_evaluation_v1.py"
    )
    spec = importlib.util.spec_from_file_location("evaluation_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def args(monkeypatch, target="target_home_margin"):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluate",
            "--model-name",
            "generic",
            "--model-version",
            "v1",
            "--season",
            "2026",
            "--week",
            "5",
            "--target-name",
            target,
        ],
    )


@pytest.mark.parametrize("eligible", [True, False])
def test_cli_success(monkeypatch, capsys, eligible):
    module = cli()
    args(monkeypatch)
    candidates = (
        [s.EvaluationCandidate(publication(), s.EligibilityStatus.EVALUABLE, 3)] if eligible else []
    )
    result = run(monkeypatch, candidates)
    engine = MagicMock()
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    monkeypatch.setattr(module, "run_evaluation", lambda engine, scope: result)
    assert module.main() == 0
    engine.dispose.assert_called_once()
    assert (
        "Publication-level" if eligible else "no evaluable publications"
    ) in capsys.readouterr().out


def test_cli_unsupported_before_db(monkeypatch):
    module = cli()
    args(monkeypatch, "total")
    build = MagicMock()
    monkeypatch.setattr(module, "build_engine", build)
    assert module.main() == 1
    build.assert_not_called()


@pytest.mark.parametrize("error", [ValueError("invalid state"), SQLAlchemyError("database failed")])
def test_cli_failure(monkeypatch, error):
    module = cli()
    args(monkeypatch)
    engine = MagicMock()
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    monkeypatch.setattr(module, "run_evaluation", MagicMock(side_effect=error))
    assert module.main() == 1
    engine.dispose.assert_called_once()
