"""Read persisted publication eligibility against canonical results; never write.

Callers own the Connection and transaction. Use one REPEATABLE READ snapshot
when a consistent multi-publication batch is required. No engine is opened here.
"""

from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import text

from nfl_quant.models.spread_home_margin.definitions import SPREAD_TARGET
from nfl_quant.predictions.prospective_evaluation.domain import (
    EvaluationValidationError,
    actual_home_margin,
)
from nfl_quant.predictions.prospective_ledger.repository import StoredPublication, get_publication

_KEYS_SQL = text("""
    SELECT publication_key FROM predictions.prospective_prediction_ledger
    WHERE model_name = :model_name AND model_version = :model_version
      AND season = :season AND week = :week AND target_name = :target_name
    ORDER BY kickoff_at, game_id, publication_key
""")
_RESULT_SQL = text("""
    SELECT g.game_id, g.game_status, g.kickoff_at,
           r.game_id AS result_game_id, r.home_score, r.away_score
    FROM core.game AS g
    LEFT JOIN core.game_result AS r ON r.game_id = g.game_id
    WHERE g.game_id = :game_id
""")


class EligibilityStatus(StrEnum):
    EVALUABLE = "evaluable"
    NOT_FINAL_YET = "not_final_yet"
    NOT_PROSPECTIVELY_PUBLISHED = "not_prospectively_published"
    UNSUPPORTED_TARGET = "unsupported_target"
    INVALID_FINAL_RESULT = "invalid_final_result"


@dataclass(frozen=True, slots=True)
class EvaluationCandidate:
    publication: StoredPublication
    status: EligibilityStatus
    actual_value: float | None = None


def load_candidate(connection, publication_key):
    """None means no persisted publication; noneligible rows retain explicit status.

    Only storage-sourced publications enter this boundary. Corrupt ledger rows
    raise the existing repository/domain error. Current kickoff is not substituted
    for frozen kickoff; season/week are likewise not compared after rescheduling.
    """
    publication = get_publication(connection, publication_key)
    if publication is None:
        return None
    prediction = publication.prediction
    if publication.published_at > prediction.kickoff_at:
        return EvaluationCandidate(publication, EligibilityStatus.NOT_PROSPECTIVELY_PUBLISHED)
    if prediction.target_name != SPREAD_TARGET:
        return EvaluationCandidate(publication, EligibilityStatus.UNSUPPORTED_TARGET)
    result = (
        connection.execute(_RESULT_SQL, {"game_id": prediction.game_id}).mappings().one_or_none()
    )
    if result is None or result["game_id"] != prediction.game_id:
        return EvaluationCandidate(publication, EligibilityStatus.INVALID_FINAL_RESULT)
    if result["game_status"] != "final":
        return EvaluationCandidate(publication, EligibilityStatus.NOT_FINAL_YET)
    if result["result_game_id"] != prediction.game_id:
        return EvaluationCandidate(publication, EligibilityStatus.INVALID_FINAL_RESULT)
    try:
        actual = actual_home_margin(result["home_score"], result["away_score"])
    except EvaluationValidationError:
        return EvaluationCandidate(publication, EligibilityStatus.INVALID_FINAL_RESULT)
    return EvaluationCandidate(publication, EligibilityStatus.EVALUABLE, actual)


def load_candidates(connection, *, model_name, model_version, season, week, target_name):
    """Fixed bound scope, every publication retained; no collapse/latest-by-game policy.

    Unsupported targets may be explicitly queried and receive their own status.
    This small reader reuses ledger validation rather than duplicating its decoder.
    """
    for name, value in (
        ("model_name", model_name),
        ("model_version", model_version),
        ("target_name", target_name),
    ):
        if not isinstance(value, str) or not value.strip():
            raise EvaluationValidationError(f"{name} must be nonblank")
    for name, value in (("season", season), ("week", week)):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise EvaluationValidationError(f"{name} must be a positive integer")
    keys = (
        connection.execute(
            _KEYS_SQL,
            dict(
                model_name=model_name,
                model_version=model_version,
                season=season,
                week=week,
                target_name=target_name,
            ),
        )
        .mappings()
        .all()
    )
    candidates = []
    for row in keys:
        candidate = load_candidate(connection, row["publication_key"])
        if candidate is None:
            raise EvaluationValidationError("Persisted publication disappeared during scoped read")
        candidates.append(candidate)
    return tuple(candidates)
