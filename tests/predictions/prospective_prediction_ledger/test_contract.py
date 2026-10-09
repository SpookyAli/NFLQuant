"""Public immutable candidate, canonical identity, and domain-validation contracts."""

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256

import pytest

from nfl_quant.predictions.prospective_ledger import (
    SCHEMA_VERSION,
    PredictionValidationError,
    ProspectivePrediction,
    validate_prediction,
)

KICKOFF = datetime(2026, 10, 9, 0, 15, tzinfo=UTC)
CUTOFF = datetime(2026, 10, 8, 12, tzinfo=UTC)


def candidate(**changes):
    fields = dict(
        game_id=100,
        model_name="generic_model",
        model_version="v1",
        feature_set_version="features_v1",
        target_name="generic_target",
        season=2026,
        week=5,
        kickoff_at=KICKOFF,
        information_cutoff_at=CUTOFF,
        prediction_generated_at=CUTOFF + timedelta(hours=1),
        predicted_value=-2.5,
        model_artifact_sha256="a" * 64,
        training_fingerprint="training-semantic-version",
        target_fingerprint="target-semantic-version",
        generator="test_generator",
    )
    fields.update(changes)
    return ProspectivePrediction(**fields)


def test_valid_generic_candidate_and_schema():
    record = candidate()
    assert record.schema_version == SCHEMA_VERSION == "prospective_prediction_ledger_v1"
    assert record.predicted_value == -2.5
    assert len(record.publication_key) == 64
    assert int(record.publication_key, 16) >= 0
    validate_prediction(record)
    assert not hasattr(record, "published_at")


def test_canonical_key_known_representation():
    canonical = (
        '{"game_id":100,"information_cutoff_at":"2026-10-08T12:00:00.000000+00:00",'
        '"model_name":"generic_model","model_version":"v1"}'
    )
    assert candidate().publication_key == sha256(canonical.encode("utf-8")).hexdigest()
    assert candidate().publication_key == candidate().publication_key


def test_timezone_equivalence_preserves_instant_and_identity():
    offset = timezone(timedelta(hours=-5))
    record = candidate(
        information_cutoff_at=CUTOFF.astimezone(offset),
        kickoff_at=KICKOFF.astimezone(offset),
        prediction_generated_at=(CUTOFF + timedelta(hours=1)).astimezone(offset),
    )
    assert record.publication_key == candidate().publication_key
    assert record.information_cutoff_at == CUTOFF
    assert record.kickoff_at.tzinfo is UTC
    assert record.prediction_generated_at.tzinfo is UTC


@pytest.mark.parametrize(
    "field,value",
    [
        ("game_id", 101),
        ("model_name", "other_model"),
        ("model_version", "v2"),
        ("information_cutoff_at", CUTOFF + timedelta(microseconds=1)),
    ],
)
def test_logical_identity_changes_key(field, value):
    assert candidate(**{field: value}).publication_key != candidate().publication_key


@pytest.mark.parametrize(
    "field,value",
    [
        ("predicted_value", 42),
        ("feature_set_version", "different_features"),
        ("target_name", "other_target"),
        ("season", 2025),
        ("week", 6),
        ("kickoff_at", KICKOFF + timedelta(hours=1)),
        ("prediction_generated_at", CUTOFF + timedelta(hours=2)),
        ("model_artifact_sha256", "b" * 64),
        ("training_fingerprint", "other_training"),
        ("target_fingerprint", "other_targets"),
        ("generator", "other_generator"),
    ],
)
def test_non_identity_values_do_not_change_key(field, value):
    assert candidate(**{field: value}).publication_key == candidate().publication_key


def test_key_has_unambiguous_string_boundaries_and_unicode():
    assert (
        candidate(model_name="ab", model_version="c").publication_key
        != candidate(model_name="a", model_version="bc").publication_key
    )
    assert (
        candidate(model_name="模型").publication_key == candidate(model_name="模型").publication_key
    )


@pytest.mark.parametrize(
    "field", ["kickoff_at", "information_cutoff_at", "prediction_generated_at"]
)
@pytest.mark.parametrize("value", [KICKOFF.replace(tzinfo=None), None, "2026-10-09T00:15:00Z"])
def test_invalid_datetimes(field, value):
    with pytest.raises(PredictionValidationError, match=field):
        candidate(**{field: value})


@pytest.mark.parametrize("cutoff", [KICKOFF, KICKOFF + timedelta(microseconds=1)])
def test_cutoff_must_be_strictly_earlier(cutoff):
    with pytest.raises(PredictionValidationError, match="strictly before"):
        candidate(information_cutoff_at=cutoff)


def test_generation_after_kickoff_rejected():
    with pytest.raises(PredictionValidationError, match="at or before"):
        candidate(prediction_generated_at=KICKOFF + timedelta(microseconds=1))


@pytest.mark.parametrize("generation", [CUTOFF, CUTOFF + timedelta(hours=1), KICKOFF])
def test_generation_need_not_equal_cutoff(generation):
    assert candidate(prediction_generated_at=generation).prediction_generated_at == generation


@pytest.mark.parametrize("delta", [timedelta(microseconds=1), timedelta(minutes=1)])
def test_generation_before_cutoff_rejected(delta):
    with pytest.raises(PredictionValidationError, match="at or after information_cutoff_at"):
        candidate(prediction_generated_at=CUTOFF - delta)


@pytest.mark.parametrize(
    "value", [float("nan"), float("inf"), -float("inf"), True, "1.5", None, complex(1, 2), 10**1000]
)
def test_invalid_predictions_have_domain_errors(value):
    with pytest.raises(PredictionValidationError, match="predicted_value"):
        candidate(predicted_value=value)


@pytest.mark.parametrize("value", [-1e100, 0, 1e100])
def test_no_football_specific_prediction_range(value):
    assert candidate(predicted_value=value).predicted_value == value


@pytest.mark.parametrize(
    "field",
    [
        "model_name",
        "model_version",
        "feature_set_version",
        "target_name",
        "generator",
        "schema_version",
        "training_fingerprint",
        "target_fingerprint",
    ],
)
@pytest.mark.parametrize("value", ["", " \t\n", None, 123])
def test_required_nonblank_strings(field, value):
    with pytest.raises(PredictionValidationError, match=field):
        candidate(**{field: value})


@pytest.mark.parametrize(
    "digest", ["", " " * 64, "a" * 63, "a" * 65, "z" * 64, "a" * 64 + "\n", None, 123]
)
def test_artifact_digest_shape(digest):
    with pytest.raises(PredictionValidationError, match="model_artifact_sha256"):
        candidate(model_artifact_sha256=digest)


def test_artifact_digest_uppercase_accepted_and_fingerprints_are_opaque():
    record = candidate(
        model_artifact_sha256="ABCDEF0123456789" * 4,
        training_fingerprint="opaque:training",
        target_fingerprint="opaque:target",
    )
    assert record.training_fingerprint == "opaque:training"


def test_other_schema_rejected():
    with pytest.raises(PredictionValidationError, match="schema_version"):
        candidate(schema_version="prospective_prediction_ledger_v2")


@pytest.mark.parametrize("field", ["game_id", "season", "week"])
@pytest.mark.parametrize("value", [0, -1, True, 1.0, "1", None])
def test_positive_integer_semantics(field, value):
    with pytest.raises(PredictionValidationError, match=field):
        candidate(**{field: value})


def test_no_arbitrary_season_or_week_cap():
    assert candidate(season=1900, week=100).week == 100


@pytest.mark.parametrize("field,value", [("predicted_value", 10), ("model_version", "changed")])
def test_immutable(field, value):
    record = candidate()
    with pytest.raises(FrozenInstanceError):
        setattr(record, field, value)
    assert not hasattr(record, "__dict__")
    changed = replace(record, **{field: value})
    assert getattr(record, field) != getattr(changed, field)
