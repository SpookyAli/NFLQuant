"""Offline immutable repository contracts using the project's fake-connection pattern."""

from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from nfl_quant.predictions.prospective_ledger import PredictionValidationError
from nfl_quant.predictions.prospective_ledger import repository as r

from .test_contract import candidate


class Result:
    def __init__(self, value=None):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def mappings(self):
        return self

    def one_or_none(self):
        return self.value


class Connection:
    """Model unique-key insert arbitration, never an update/overwrite path."""

    def __init__(self):
        self.rows = {}
        self.calls = []
        self.active = True
        self.competitor = None

    def in_transaction(self):
        return self.active

    def execute(self, statement, params):
        self.calls.append((statement, deepcopy(params)))
        key = params["publication_key"]
        if statement is r._INSERT_SQL:
            if self.competitor is not None:
                rival = self.competitor
                self.rows[rival.publication_key] = dict(
                    publication_key=rival.publication_key,
                    **{field: getattr(rival, field) for field in r._PAYLOAD_FIELDS},
                    published_at=datetime(2026, 10, 8, 13, tzinfo=UTC),
                )
                self.competitor = None
            if key in self.rows:
                return Result()
            self.rows[key] = dict(params, published_at=datetime(2026, 10, 8, 13, tzinfo=UTC))
            return Result(key)
        assert statement is r._SELECT_SQL
        return Result(self.rows.get(key))


def test_first_publication_full_roundtrip():
    connection = Connection()
    prediction = candidate()
    result = r.publish(connection, prediction)
    assert result == r.PublicationResult(r.PublicationStatus.INSERTED, prediction.publication_key)
    assert len(connection.rows) == 1
    stored = r.get_publication(connection, result.publication_key)
    assert stored.prediction == prediction
    assert stored.publication_key == prediction.publication_key
    assert stored.published_at == datetime(2026, 10, 8, 13, tzinfo=UTC)
    assert stored.published_at.tzinfo is UTC
    assert connection.calls[0][0] is r._INSERT_SQL


def test_identical_publication_preserves_every_field_and_publication_clock():
    connection = Connection()
    record = candidate()
    assert r.publish(connection, record).status == r.PublicationStatus.INSERTED
    saved = deepcopy(connection.rows)
    # Metadata is not part of payload equality, even if the original DB clock differs.
    connection.rows[record.publication_key]["published_at"] -= timedelta(days=1)
    saved = deepcopy(connection.rows)
    assert r.publish(connection, record).status == r.PublicationStatus.ALREADY_PUBLISHED
    assert connection.rows == saved and len(connection.rows) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("predicted_value", 20.5),
        ("feature_set_version", "other_features"),
        ("target_name", "other_target"),
        ("season", 2025),
        ("week", 6),
        ("kickoff_at", datetime(2026, 10, 10, tzinfo=UTC)),
        ("prediction_generated_at", datetime(2026, 10, 8, 14, tzinfo=UTC)),
        ("model_artifact_sha256", "b" * 64),
        ("training_fingerprint", "changed"),
        ("target_fingerprint", "changed"),
        ("generator", "changed"),
    ],
)
def test_material_changes_conflict_and_preserve_original(field, value):
    connection = Connection()
    record = candidate()
    r.publish(connection, record)
    saved = deepcopy(connection.rows)
    changed = replace(record, **{field: value})
    assert changed.publication_key == record.publication_key
    result = r.publish(connection, changed)
    assert result.status == r.PublicationStatus.CONFLICT
    assert result.differing_fields == (field,)
    assert result.publication_key == record.publication_key
    assert connection.rows == saved


@pytest.mark.parametrize(
    "changes",
    [
        dict(information_cutoff_at=datetime(2026, 10, 8, 12, 30, tzinfo=UTC)),
        dict(model_version="v2"),
        dict(model_name="other"),
        dict(game_id=101),
    ],
)
def test_new_logical_identity_inserts_second_row(changes):
    connection = Connection()
    record = candidate()
    assert r.publish(connection, record).status == r.PublicationStatus.INSERTED
    assert r.publish(connection, replace(record, **changes)).status == r.PublicationStatus.INSERTED
    assert len(connection.rows) == 2


def test_equivalent_offset_storage_roundtrip_idempotency():
    connection = Connection()
    record = candidate()
    r.publish(connection, record)
    offset = timezone(timedelta(hours=-5))
    row = connection.rows[record.publication_key]
    for field in ("kickoff_at", "information_cutoff_at", "prediction_generated_at", "published_at"):
        row[field] = row[field].astimezone(offset)
    stored = r.get_publication(connection, record.publication_key)
    assert stored.prediction == record
    assert stored.prediction.publication_key == record.publication_key
    assert r.publish(connection, record).status == r.PublicationStatus.ALREADY_PUBLISHED


@pytest.mark.parametrize("changed", [False, True])
def test_competing_insert_resolves_by_authoritative_unique_key(changed):
    connection = Connection()
    record = candidate()
    connection.competitor = replace(record, predicted_value=99) if changed else record
    result = r.publish(connection, record)
    assert result.status == (
        r.PublicationStatus.CONFLICT if changed else r.PublicationStatus.ALREADY_PUBLISHED
    )
    assert len(connection.rows) == 1
    assert connection.rows[record.publication_key]["predicted_value"] == (
        99 if changed else record.predicted_value
    )
    assert [sql for sql, _ in connection.calls] == [r._INSERT_SQL, r._SELECT_SQL]


def test_sql_has_targeted_no_change_conflict_and_no_publication_clock_binding():
    sql = " ".join(str(r._INSERT_SQL).split())
    assert "ON CONFLICT (publication_key) DO NOTHING RETURNING publication_key" in sql
    assert "UPDATE" not in sql and "DELETE" not in sql
    assert "published_at" not in sql
    record = candidate()
    connection = Connection()
    r.publish(connection, record)
    assert set(connection.calls[0][1]) == set(r._PAYLOAD_FIELDS) | {"publication_key"}
    assert set(r._PAYLOAD_FIELDS) == {
        "game_id",
        "model_name",
        "model_version",
        "feature_set_version",
        "target_name",
        "season",
        "week",
        "kickoff_at",
        "information_cutoff_at",
        "prediction_generated_at",
        "predicted_value",
        "model_artifact_sha256",
        "training_fingerprint",
        "target_fingerprint",
        "generator",
        "schema_version",
    }


def test_no_match_lookup():
    assert r.get_publication(Connection(), "a" * 64) is None


@pytest.mark.parametrize("value", [None, {}, "not a domain record"])
def test_only_domain_candidates_accepted(value):
    connection = Connection()
    with pytest.raises(PredictionValidationError):
        r.publish(connection, value)
    assert not connection.calls


def test_transaction_required():
    connection = Connection()
    connection.active = False
    with pytest.raises(r.PublicationRepositoryError, match="caller-owned transaction"):
        r.publish(connection, candidate())
    assert not connection.calls


def test_unrelated_integrity_error_is_not_swallowed():
    class BrokenConnection(Connection):
        def execute(self, statement, params):
            raise IntegrityError("insert", params, ValueError("Foreign key violation"))

    with pytest.raises(IntegrityError):
        r.publish(BrokenConnection(), candidate())


def test_invisible_conflict_fails_cleanly_instead_of_returning_false_outcome():
    class StaleConnection(Connection):
        def execute(self, statement, params):
            return Result()

    with pytest.raises(r.PublicationRepositoryError, match="retry the entire transaction"):
        r.publish(StaleConnection(), candidate())


@pytest.mark.parametrize(
    "field,value",
    [
        ("publication_key", "b" * 64),
        ("predicted_value", float("nan")),
        ("published_at", datetime(2026, 10, 8)),
        ("information_cutoff_at", None),
    ],
)
def test_corrupt_stored_row_has_domain_error(field, value):
    connection = Connection()
    record = candidate()
    r.publish(connection, record)
    connection.rows[record.publication_key][field] = value
    with pytest.raises(r.PublicationRepositoryError):
        r.get_publication(connection, record.publication_key)
