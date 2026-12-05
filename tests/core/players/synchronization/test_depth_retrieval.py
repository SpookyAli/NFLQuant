"""Bounded cursor API and fault ownership; no real database/buffering claim."""

import weakref
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from psycopg import Cursor

from nfl_quant.core.players.synchronization import source

from .conftest import A, DepthResult, Engine, crosswalk, data


@pytest.mark.parametrize("count", [0, 1999, 2000, 2001, 4000, 4001])
def test_fixed_batches_exhaust_without_materializing_results(count):
    engine = Engine(data())
    engine.inputs["crosswalk"] = [crosswalk(index=3 * i + 1) for i in range(count)]
    result = source._load_depth_crosswalk(engine, 1, [A])
    assert len(result) == count
    assert [r["raw_depth_chart_id"] for r in result] == [3 * i + 1 for i in range(count)]
    assert len(engine.calls) == 4
    for ordinal, (statement, parameters, options) in enumerate(engine.execution_calls):
        assert statement is source.DEPTH_SQL[ordinal % 2]
        assert parameters == dict(
            source_id=1, gsis_ids=[A], espn_ids=["123"] if ordinal > 1 and count else []
        )
        assert options == dict(stream_results=True, max_row_buffer=2000)
    for result in engine.depth_results:
        assert result.requests and set(result.requests) == {2000}
        assert max(result.returned) <= 2000 and result.returned[-1] == 0
        assert result.closed and result.server_cursor.closed
        assert result.full_materializations == 0


@pytest.mark.parametrize(
    "name,driver,supported",
    [
        ("sqlite", "psycopg", True),
        ("postgresql", "psycopg2", True),
        ("postgresql", "psycopg", False),
        ("postgresql", "psycopg", None),
    ],
)
def test_unsupported_capability_fails_before_depth_execution(name, driver, supported):
    engine = Engine(data())
    engine.dialect = SimpleNamespace(
        name=name, driver=driver, supports_server_side_cursors=supported
    )
    with pytest.raises(ValueError, match="requires PostgreSQL"):
        source._load_depth_crosswalk(engine, 1, [A])
    assert engine.calls == []


@pytest.mark.parametrize("cursor", [None, Mock(spec=Cursor)])
def test_unverifiable_or_client_cursor_is_closed_and_rejected(cursor):
    engine = Engine(data())
    engine.depth_faults[0] = dict(cursor=cursor)
    with pytest.raises(ValueError, match="named psycopg server cursor"):
        source._load_depth_crosswalk(engine, 1, [A])
    assert len(engine.calls) == 1
    assert engine.depth_results[0].closed
    assert engine.depth_results[0].requests == []


@pytest.mark.parametrize("attribute,value", [("name", ""), ("withhold", True), ("closed", True)])
def test_named_cursor_capabilities_are_observed(attribute, value, monkeypatch):
    engine = Engine(data())
    original = DepthResult.mappings
    # Observe capabilities before mapping setup, not after consumption.
    original_init = DepthResult.__init__

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        setattr(self.server_cursor, attribute, value)

    monkeypatch.setattr(DepthResult, "__init__", init)
    with pytest.raises(ValueError, match="named psycopg server cursor"):
        source._load_depth_crosswalk(engine, 1, [A])
    assert DepthResult.mappings is original
    assert engine.depth_results[0].requests == []


@pytest.mark.parametrize("stage", ["execute_error", "mapping_error", "fetch_error"])
def test_primary_open_mapping_or_partial_fetch_failure_propagates(stage):
    engine = Engine(data())
    engine.inputs["crosswalk"] = [crosswalk(index=i + 1) for i in range(2001)]
    primary = RuntimeError("primary")
    engine.depth_faults[0] = {stage: primary, "fail_fetch_call": 2}
    with pytest.raises(RuntimeError) as caught:
        source._load_depth_crosswalk(engine, 1, [A])
    assert caught.value is primary
    assert len(engine.calls) == 1
    if stage != "execute_error":
        result = engine.depth_results[0]
        assert result.closed and result.server_cursor.closed
        assert len(result.requests) == (1 if stage == "fetch_error" else 0)


def test_over_bound_batch_is_rejected_before_row_processing():
    engine = Engine(data())
    engine.depth_faults[0] = dict(over_bound=True)
    with pytest.raises(ValueError, match="exceeded the fixed batch bound"):
        source._load_depth_crosswalk(engine, 1, [A])
    assert len(engine.calls) == 1
    assert engine.depth_results[0].closed


@pytest.mark.parametrize("stage", ["cursor_close_error", "result_close_error"])
def test_explicit_cleanup_failure_cannot_report_success(stage):
    engine = Engine(data())
    error = RuntimeError("close failed")
    engine.depth_faults[0] = {stage: error}
    with pytest.raises(RuntimeError) as caught:
        with source._depth_result(
            engine, source.DEPTH_SQL[0], dict(source_id=1, gsis_ids=[], espn_ids=[])
        ):
            pass
    assert caught.value is error
    assert len(engine.calls) == 1


@pytest.mark.parametrize("primary", [ValueError("consumer"), KeyboardInterrupt("cancelled")])
def test_cleanup_failure_preserves_primary_error_or_cancellation(primary):
    engine = Engine(data())
    engine.depth_faults[0] = dict(
        cursor_close_error=RuntimeError("close"), result_close_error=OSError("result close")
    )
    with pytest.raises(type(primary)) as caught:
        with source._depth_result(
            engine, source.DEPTH_SQL[0], dict(source_id=1, gsis_ids=[], espn_ids=[])
        ):
            raise primary
    assert caught.value is primary
    assert len(primary.__notes__) >= 2
    assert all("cleanup failed" in note for note in primary.__notes__)


def test_suppressed_automatic_close_failure_is_not_repaired_into_success():
    engine = Engine(data())
    engine.depth_faults[0] = dict(cursor_close_error=RuntimeError("automatic close"))
    with pytest.raises(ValueError, match="automatic closure failed") as caught:
        source._load_depth_crosswalk(engine, 1, [A])
    assert "cleanup failed" in caught.value.__notes__[0]
    assert len(engine.calls) == 1


def test_consumed_batch_container_is_released_before_next_fetch(monkeypatch):
    class Batch(list):
        pass

    previous = None
    fetch = DepthResult.fetchmany

    def bounded(self, size):
        nonlocal previous
        assert previous is None or previous() is None
        batch = Batch(fetch(self, size))
        previous = weakref.ref(batch)
        return batch

    monkeypatch.setattr(DepthResult, "fetchmany", bounded)
    engine = Engine(data())
    engine.inputs["crosswalk"] = [crosswalk(index=i + 1) for i in range(2001)]
    assert len(source._load_depth_crosswalk(engine, 1, [A])) == 2001


def test_query_local_options_do_not_modify_caller_or_other_queries():
    engine = Engine(data())
    source.load_inputs(engine, 1, [dict(season=2024, ingestion_run_id=53)])
    assert engine.options == []
    assert len(engine.depth_results) == 4
    for statement, _, options in engine.execution_calls:
        assert (options is not None) == (statement in source.DEPTH_SQL)


@pytest.mark.parametrize("dialect", [None, SimpleNamespace()])
def test_missing_capability_observation_fails_before_query(dialect):
    engine = Engine(data())
    engine.dialect = dialect
    with pytest.raises(ValueError, match="requires PostgreSQL"):
        source._load_depth_crosswalk(engine, 1, [A])
    assert not engine.calls


def test_local_result_close_must_be_observable(monkeypatch):
    engine = Engine(data())
    monkeypatch.setattr(DepthResult, "close", lambda self: None)
    with pytest.raises(ValueError, match="local closure could not be verified"):
        source._load_depth_crosswalk(engine, 1, [A])
    assert len(engine.calls) == 1


def test_partial_fetch_error_remains_primary_if_cursor_cleanup_also_fails():
    engine = Engine(data())
    engine.inputs["crosswalk"] = [crosswalk(index=i + 1) for i in range(2001)]
    primary = RuntimeError("partial fetch")
    engine.depth_faults[0] = dict(
        fetch_error=primary, fail_fetch_call=2, cursor_close_error=OSError("cleanup")
    )
    with pytest.raises(RuntimeError) as caught:
        source._load_depth_crosswalk(engine, 1, [A])
    assert caught.value is primary and "cleanup failed" in primary.__notes__[0]
    assert len(engine.calls) == 1


def test_legacy_profiler_candidate_api_is_explicitly_pending():
    from nfl_quant.diagnostics.remediation_profiling.metrics import Recorder
    from nfl_quant.diagnostics.remediation_profiling.sql import Connection, Queries

    engine = Engine(data())
    proxy = Connection(engine, Recorder(), Queries())
    with pytest.raises(TypeError, match="execution_options"):
        source._load_depth_crosswalk(proxy, 1, [A])
    assert not engine.calls  # No unbounded or guard-bypassing fallback.
