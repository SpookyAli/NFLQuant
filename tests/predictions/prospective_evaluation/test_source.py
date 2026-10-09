"""Persisted fake rows and canonical final results; all executed statements are reads."""

from dataclasses import fields, replace
from datetime import timedelta

import pytest
from test_domain import publication

from nfl_quant.predictions.prospective_evaluation import evaluate_prediction
from nfl_quant.predictions.prospective_evaluation import source as s
from nfl_quant.predictions.prospective_ledger import repository as ledger


class Result:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def one_or_none(self):
        return self.rows[0] if self.rows else None

    def all(self):
        return self.rows


class Connection:
    def __init__(self, publications, **changes):
        self.rows = {
            p.publication_key: dict(
                publication_key=p.publication_key,
                **{f.name: getattr(p.prediction, f.name) for f in fields(p.prediction)},
                published_at=p.published_at,
            )
            for p in publications
        }
        self.result = dict(
            game_id=100,
            result_game_id=100,
            game_status="final",
            home_score=27,
            away_score=20,
            kickoff_at=publications[0].prediction.kickoff_at + timedelta(days=2),
        )
        self.result.update(changes)
        self.calls = []

    def execute(self, statement, params):
        self.calls.append((statement, params))
        assert str(statement).lstrip().startswith("SELECT")
        if statement is ledger._SELECT_SQL:
            row = self.rows.get(params["publication_key"])
            return Result([] if row is None else [row])
        if statement is s._RESULT_SQL:
            return Result([self.result])
        assert statement is s._KEYS_SQL
        return Result(
            [
                {"publication_key": key}
                for key, row in self.rows.items()
                if all(row[name] == value for name, value in params.items())
            ]
        )


def test_final_rescheduled_integration_and_readonly():
    p = publication()
    c = Connection([p])
    candidate = s.load_candidate(c, p.publication_key)
    assert candidate.status == s.EligibilityStatus.EVALUABLE
    assert candidate.publication == p
    assert candidate.actual_value == 7
    result = evaluate_prediction(
        candidate.publication,
        actual_value=candidate.actual_value,
        target_name=candidate.publication.prediction.target_name,
    )
    assert result.prediction_error == 0
    assert candidate.publication.prediction.kickoff_at != c.result["kickoff_at"]


@pytest.mark.parametrize("status", ["scheduled", "in_progress", "postponed", "cancelled"])
def test_not_final_even_with_scores(status):
    p = publication()
    candidate = s.load_candidate(Connection([p], game_status=status), p.publication_key)
    assert candidate.status == s.EligibilityStatus.NOT_FINAL_YET
    assert candidate.actual_value is None


@pytest.mark.parametrize(
    "delta,eligible", [(timedelta(microseconds=1), False), (timedelta(0), True)]
)
def test_publication_boundary(delta, eligible):
    p = publication()
    p = replace(p, published_at=p.prediction.kickoff_at + delta)
    c = Connection([p])
    before = repr(c.rows)
    candidate = s.load_candidate(c, p.publication_key)
    assert (candidate.status == s.EligibilityStatus.EVALUABLE) == eligible
    assert repr(c.rows) == before
    if not eligible:
        assert candidate.status == s.EligibilityStatus.NOT_PROSPECTIVELY_PUBLISHED


def test_multiple_publications_scoped_and_tie():
    p = publication()
    prediction = replace(
        p.prediction, information_cutoff_at=p.prediction.information_cutoff_at - timedelta(hours=1)
    )
    q = replace(p, publication_key=prediction.publication_key, prediction=prediction)
    other = publication(target="other")
    other_prediction = replace(other.prediction, model_version="other_version")
    other = replace(
        other, prediction=other_prediction, publication_key=other_prediction.publication_key
    )
    candidates = s.load_candidates(
        Connection([p, q, other], home_score=20, away_score=20),
        model_name="generic",
        model_version="v1",
        season=2026,
        week=5,
        target_name="target_home_margin",
    )
    assert len(candidates) == 2
    assert {c.publication.publication_key for c in candidates} == {
        p.publication_key,
        q.publication_key,
    }
    assert all(
        c.actual_value == 0 and c.status == s.EligibilityStatus.EVALUABLE for c in candidates
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"home_score": None},
        {"away_score": -1},
        {"home_score": True},
        {"away_score": 20.0},
        {"result_game_id": None},
        {"result_game_id": 101},
        {"game_id": 101},
    ],
)
def test_invalid_final(changes):
    p = publication()
    candidate = s.load_candidate(Connection([p], **changes), p.publication_key)
    assert candidate.status == s.EligibilityStatus.INVALID_FINAL_RESULT
    assert candidate.actual_value is None


def test_unsupported_and_missing_publication():
    p = publication(target="total")
    c = Connection([p])
    assert s.load_candidate(c, p.publication_key).status == s.EligibilityStatus.UNSUPPORTED_TARGET
    assert s.load_candidate(c, "b" * 64) is None
