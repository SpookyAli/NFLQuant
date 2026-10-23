"""Fake PostgreSQL insert/unique/lookup boundaries; no actual database needed."""

from copy import deepcopy
from datetime import timedelta

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.dml import Insert
from test_player_stats_contract import NOW, adapt, payload

from nfl_quant.ingestion.nflverse import player_stats_repository as r


class Result:
    def __init__(self, rows):
        self.rows = rows

    def scalar_one_or_none(self):
        return self.rows

    def all(self):
        return self.rows

    def mappings(self):
        return self


class Connection:
    def __init__(self):
        self.versions = {}
        self.memberships = {}
        self.calls = []
        self.run_source = 1
        self.active = True

    def in_transaction(self):
        return self.active

    def execute(self, statement, parameters=None):
        self.calls.append((statement, parameters))
        if statement is r.RUN_SOURCE_SQL:
            return Result(self.run_source)
        if isinstance(statement, Insert):
            compiled = statement.compile(dialect=postgresql.dialect())
            params = compiled.params
            count = (
                sum(name.startswith("raw_player_stats_id_m") for name in params)
                if statement.table is r.OBSERVATION
                else sum(name.startswith("source_id_m") for name in params)
            )
            inserted = []
            for index in range(count):
                suffix = f"_m{index}"
                row = {
                    name[: -len(suffix)]: value
                    for name, value in params.items()
                    if name.endswith(suffix)
                }
                if statement.table is r.RAW:
                    key = (
                        row["source_id"],
                        row["source_partition_season"],
                        row["source_record_hash"],
                    )
                    if key not in self.versions:
                        row["raw_player_stats_id"] = len(self.versions) + 1
                        self.versions[key] = deepcopy(row)
                        inserted.append((row["raw_player_stats_id"],))
                else:
                    key = (row["ingestion_run_id"], row["raw_player_stats_id"])
                    if key not in self.memberships:
                        self.memberships[key] = deepcopy(row)
                        inserted.append((row["raw_player_stats_id"],))
            return Result(inserted)
        if hasattr(statement, "selected_columns"):
            return Result(list(self.versions.values()))
        return Result(None)


def persist(c, record, run=1):
    return r.persist_records(c, [record], source_id=1, ingestion_run_id=run, batch_size=100)


def test_a_b_a_versions_and_memberships():
    c = Connection()
    first = adapt()
    assert persist(c, first).new_versions_inserted == 1
    original = deepcopy(c.versions)
    changed = adapt(payload(receiving_yards=13), now=NOW + timedelta(days=1))
    assert persist(c, changed, 2).new_versions_inserted == 1
    third = adapt(now=NOW + timedelta(days=2))
    result = persist(c, third, 3)
    assert result == r.PersistenceResult(0, 1, 1)
    assert len(c.versions) == 2 and len(c.memberships) == 3
    key = next(iter(original))
    assert c.versions[key] == original[key]
    assert c.memberships[(3, 1)]["observed_at"] == third["first_observed_at"]
    saved = deepcopy(c.memberships)
    assert persist(c, third, 3).observations_inserted == 0
    assert c.memberships == saved
    for statement, _ in c.calls:
        sql = str(statement.compile(dialect=postgresql.dialect()))
        assert "DO UPDATE" not in sql and not sql.lstrip().startswith(("UPDATE", "DELETE"))


def test_uniqueness_arbitrates_existing_concurrent_winner():
    c = Connection()
    record = adapt()
    persist(c, record)
    assert persist(c, record, 2) == r.PersistenceResult(0, 1, 1)
    assert len(c.versions) == 1


def test_lock_parameterized_and_provenance_guard():
    c = Connection()
    r.lock_partition(c, 2024)
    assert c.calls[-1][1] == dict(namespace=r.LOCK_NAMESPACE, season=2024)
    c.run_source = 9
    with pytest.raises(ValueError, match="Source"):
        persist(c, adapt())
    assert not c.versions and not c.memberships


def test_payload_projection_guard_and_transaction():
    c = Connection()
    record = adapt()
    record["targets"] = 9
    with pytest.raises(ValueError, match="projection"):
        persist(c, record)
    c.active = False
    with pytest.raises(ValueError, match="transaction"):
        persist(c, adapt())


def test_batches_return_counts():
    c = Connection()
    records = [adapt(payload(player_id=str(i))) for i in range(3)]
    result = r.persist_records(c, records, source_id=1, ingestion_run_id=1, batch_size=2)
    assert result == r.PersistenceResult(3, 0, 3)
