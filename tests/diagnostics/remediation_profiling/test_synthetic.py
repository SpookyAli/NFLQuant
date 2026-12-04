"""Instrument the accepted discovery, not a replacement resolver."""

import copy
import socket

import pytest
from sqlalchemy import text

from nfl_quant.core.players.remediation import discovery
from nfl_quant.diagnostics.remediation_profiling.artifacts import semantic_compare
from nfl_quant.diagnostics.remediation_profiling.instrumentation import instrument
from nfl_quant.diagnostics.remediation_profiling.metrics import Recorder, batch_summary
from nfl_quant.diagnostics.remediation_profiling.safety import no_database
from nfl_quant.diagnostics.remediation_profiling.sql import (
    Connection,
    Engine,
    Queries,
    SafetyViolation,
)
from nfl_quant.diagnostics.remediation_profiling.synthetic import SyntheticEngine, evidence, run


@pytest.fixture
def report(tmp_path):
    with no_database():
        return run(SyntheticEngine(), evidence(tmp_path))


def test_real_discovery_unwrapped_minimal_and_instrumented_are_equivalent(tmp_path):
    manifest = evidence(tmp_path)
    original = discovery.load_inputs
    with no_database():
        reference = run(SyntheticEngine(), manifest)
        for enabled in (False, True):
            recorder = Recorder()
            fixture = SyntheticEngine()
            with instrument(recorder, enabled):
                actual = run(Engine(fixture, recorder), manifest)
            assert fixture.closed
            assert semantic_compare(actual, reference)["semantic_match"]
            assert recorder.populations["rows"] == recorder.populations["runs"] == 1
            assert recorder.populations["pbp"]["field_state_evaluations"] == 2001 * 48
            assert recorder.populations["pbp"]["counts"]["matching_field_occurrences"] == 1
            assert recorder.populations["pbp"]["counts"]["noneligible_run_versions"] == 1
            batches = batch_summary(recorder)
            assert [b["rows"] for b in batches["batches"]] == [2000, 1, 0]
            assert batches["nonempty_batches"] == 2 and batches["terminal_empty_batch"]
            assert recorder.sql["Q_PBP_KEYSET"]["calls"] == 3
            assert recorder.sql["Q_PBP_KEYSET"]["rows"] == 2001
            assert all(m["failures"] == 0 for m in recorder.metrics.values())
    assert discovery.load_inputs is original


def test_comparison_ignores_only_creation_clock(report):
    changed = copy.deepcopy(report)
    changed["created_at"] = "2030-01-02T00:00:00+00:00"
    assert semantic_compare(changed, report)["semantic_match"]


def test_changed_fingerprint_is_rejected(report):
    changed = copy.deepcopy(report)
    changed["discovery_fingerprint"] = "0" * 64
    with pytest.raises(ValueError):
        semantic_compare(changed, report)


def test_rehashed_semantic_change_is_reported_without_forcing_equality(report):
    from nfl_quant.core.players.remediation.contracts import digest

    changed = copy.deepcopy(report)
    changed["source_snapshot_fingerprint"] = "0" * 64
    changed["discovery_fingerprint"] = digest(
        {k: v for k, v in changed.items() if k not in {"created_at", "discovery_fingerprint"}}
    )
    result = semantic_compare(changed, report)
    assert result["semantic_match"] is False
    assert result["differing_surfaces"] == ["discovery_fingerprint", "source_snapshot_fingerprint"]
    assert result["attribution"] == "DATABASE_DRIFT_OR_INSTRUMENTATION_UNESTABLISHED"


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM core.player",
        "UPDATE core.player SET player_id=1",
        "CREATE TABLE x (id int)",
        "SELECT pg_advisory_xact_lock(1)",
        "SELECT * FROM core.player FOR UPDATE",
        "VACUUM",
        "EXPLAIN ANALYZE SELECT 1",
        "SELECT unknown_function()",
    ],
)
def test_unrecognized_or_mutating_queries_fail_closed(statement):
    connection = Connection(SyntheticEngine(), Recorder(), Queries())
    with pytest.raises(SafetyViolation, match="UNRECOGNIZED_SQL"):
        connection.execute(text(statement))


def test_business_query_requires_all_protections_before_execution():
    from nfl_quant.core.players.synchronization.source import RUN_SQL

    connection = Connection(SyntheticEngine(), Recorder(), Queries())
    with pytest.raises(SafetyViolation, match="UNPROTECTED_QUERY"):
        connection.execute(RUN_SQL, dict(run_id=9001))


def test_wrong_readonly_status_is_fatal():
    from nfl_quant.diagnostics.remediation_profiling.synthetic import Rows

    fixture = SyntheticEngine()
    connection = Connection(fixture, Recorder(), Queries())
    for statement in (
        "SET TRANSACTION READ ONLY",
        "SET LOCAL statement_timeout = '15s'",
        "SET LOCAL lock_timeout = '2s'",
    ):
        connection.execute(text(statement))
    result = connection.execute(text("SHOW transaction_read_only"))
    result.value = Rows(scalar="off")
    with pytest.raises(SafetyViolation, match="PROTECTION_VERIFICATION_FAILED"):
        result.scalar_one()


def test_tripwires_block_engine_network_and_player_store():
    import sqlalchemy
    from sqlalchemy.engine import Engine as DatabaseEngine

    from nfl_quant.core.players.identity import PlayerStore
    from nfl_quant.db import engine

    with no_database():
        for operation in (
            engine.build_engine,
            lambda: engine.create_engine("SECRET"),
            lambda: sqlalchemy.create_engine("SECRET"),
            lambda: DatabaseEngine.connect(None),
            lambda: socket.create_connection(("example.invalid", 1)),
            lambda: PlayerStore(None),
        ):
            with pytest.raises(SafetyViolation, match="NO_DATABASE_TRIPWIRE"):
                operation()
