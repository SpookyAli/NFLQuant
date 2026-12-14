"""Actual accepted oracle and frozen candidate, progressive fake SQL results only."""

import copy
import subprocess
import types
from contextlib import contextmanager
from hashlib import sha256
from unittest.mock import patch

import pytest
from sqlalchemy import text

from nfl_quant.core.players import synchronization
from nfl_quant.core.players.remediation import discovery, repository
from nfl_quant.diagnostics.remediation_memory_comparison.instrumentation import instrument
from nfl_quant.diagnostics.remediation_memory_comparison.proxy import (
    Connection,
    Engine,
    retrieval_gate,
)
from nfl_quant.diagnostics.remediation_memory_comparison.synthetic import Engine as Fixture
from nfl_quant.diagnostics.remediation_memory_comparison.synthetic import Rows
from nfl_quant.diagnostics.remediation_profiling.metrics import Recorder
from nfl_quant.diagnostics.remediation_profiling.safety import no_database
from nfl_quant.diagnostics.remediation_profiling.sql import CONTROLS, Queries, SafetyViolation
from nfl_quant.diagnostics.remediation_profiling.synthetic import evidence, run


@pytest.fixture(scope="module")
def original_source():
    blob = subprocess.check_output(
        [
            "git",
            "show",
            "5237d85045a4138764ed06fc67b3eaa6aa67ca26:src/nfl_quant/core/players/synchronization/source.py",
        ]
    )
    assert (
        sha256(blob).hexdigest()
        == "b143b823d8d9455c83c2e984ec6e8d21fa66db330c92ac578feaf9ff44fce9d9"
    )
    module = types.ModuleType("comparison_exact_original")
    exec(compile(blob, "accepted_original_source", "exec"), module.__dict__)
    return module


@contextmanager
def bound_original(module):
    with (
        patch.object(synchronization, "source", module),
        patch.object(discovery, "load_inputs", module.load_inputs),
        patch.object(repository, "DEPTH_SQL", module.DEPTH_SQL),
    ):
        yield


def synthetic_run(tmp_path, arm, count, espn=None, detailed=False):
    recorder = Recorder()
    engine = Engine(Fixture(count, espn), recorder, arm, 99)
    with no_database(), instrument(recorder, engine, detailed=detailed) as fp:
        with recorder.stage("DISCOVERY"):
            report = run(engine, evidence(tmp_path))
    return report, copy.deepcopy(fp), engine, recorder


@pytest.mark.parametrize("count", [0, 1999, 2000, 2001, 4000, 4001])
def test_original_candidate_complete_membership_and_existing_fingerprints(
    tmp_path, original_source, count
):
    original_dir = tmp_path / "original"
    original_dir.mkdir()
    candidate_dir = tmp_path / "candidate"
    candidate_dir.mkdir()
    with bound_original(original_source):
        old, oldfp, oldengine, _ = synthetic_run(original_dir, "original", count)
    new, newfp, newengine, _ = synthetic_run(candidate_dir, "candidate", count)
    old.pop("created_at")
    new.pop("created_at")
    assert old == new and oldfp == newfp
    assert retrieval_gate(oldengine.depth_report(), "original")
    assert retrieval_gate(newengine.depth_report(), "candidate")
    assert sum(q["rows"] for q in newengine.depth_report()["queries"]) == 2 * count
    for q in newengine.depth_report()["queries"]:
        assert q["max_requested"] == 2000 and q["max_returned"] <= 2000
        assert q["terminal_exhaustion"] and q["cursor_close_attempts"] == 1
        assert len(q["returned_counts"]) <= 2001
        assert not q["all_calls"] and "cursor_name" not in q


@pytest.mark.parametrize("detailed", [False, True])
def test_fingerprint_observer_exists_in_both_modes(tmp_path, detailed):
    _, fp, e, rec = synthetic_run(tmp_path, "candidate", 1, "123", detailed)
    assert len(fp["plan_fingerprint"]) == len(fp["snapshot_fingerprint"]) == 64
    assert fp["source_rows"] == 1 and fp["candidate_count"] == 1
    assert rec.metrics["LOAD"]["calls"] == rec.metrics["DISCOVERY"]["calls"] == 1
    assert e.depth_report()["acquisition_seconds"] > 0


def protected(recorder):
    connection = Connection(Fixture(), recorder, Queries(), "candidate", 99)
    for sql in CONTROLS:
        result = connection.execute(text(sql))
        if sql.startswith("SHOW"):
            result.scalar_one()
    return connection


@pytest.mark.parametrize(
    "options",
    [
        None,
        {},
        dict(stream_results=True, max_row_buffer=2001),
        dict(stream_results=True, max_row_buffer=2000.0),
        dict(stream_results=True, max_row_buffer=2000, other=True),
    ],
)
def test_candidate_options_are_exact(options):
    rec = Recorder()
    c = protected(rec)
    with rec.stage("LOAD"), pytest.raises(SafetyViolation):
        c.execute(
            synchronization.source.DEPTH_SQL[0],
            dict(source_id=99, gsis_ids=[], espn_ids=[]),
            execution_options=options,
        )
    assert c.depth == []


def test_unprotected_unknown_order_and_unrelated_options_rejected():
    rec = Recorder()
    c = Connection(Fixture(), rec, Queries(), "candidate", 99)
    with rec.stage("LOAD"), pytest.raises(SafetyViolation, match="UNPROTECTED"):
        c.execute(
            synchronization.source.DEPTH_SQL[0],
            dict(source_id=99, gsis_ids=[], espn_ids=[]),
            execution_options=dict(stream_results=True, max_row_buffer=2000),
        )
    c = protected(rec)
    with pytest.raises(SafetyViolation):
        c.execute(text("DELETE FROM core.player"))
    with pytest.raises(SafetyViolation):
        c.execute(
            text("SELECT 1"), execution_options=dict(stream_results=True, max_row_buffer=2000)
        )
    with rec.stage("LOAD"), pytest.raises(SafetyViolation, match="DEPTH_ORDER_INVALID"):
        c.execute(
            synchronization.source.DEPTH_SQL[1],
            dict(source_id=99, gsis_ids=[], espn_ids=[]),
            execution_options=dict(stream_results=True, max_row_buffer=2000),
        )


def test_cancelled_fetch_allows_cleanup(tmp_path):
    rec = Recorder(tmp_path)
    c = protected(rec)
    with rec.stage("LOAD"):
        result = c.execute(
            synchronization.source.DEPTH_SQL[0],
            dict(source_id=99, gsis_ids=[], espn_ids=[]),
            execution_options=dict(stream_results=True, max_row_buffer=2000),
        )
        (tmp_path / "_cancel").touch()
        with pytest.raises(SafetyViolation, match="CANCELLED"):
            result.mappings().fetchmany(2000)
        result.cursor.close()
        result.close()
        assert result.closed and result.metric["result_close_attempts"] == 1


@pytest.mark.parametrize(
    "failure",
    ["mapping", "partial_fetch", "cursor_close", "over_bound", "wrong_cursor", "result_close"],
)
def test_faults_preserve_failed_retrieval_not_success(tmp_path, monkeypatch, failure):
    if failure == "mapping":
        monkeypatch.setattr(
            Rows, "mappings", lambda self: (_ for _ in ()).throw(RuntimeError("mapping"))
        )
    elif failure == "partial_fetch":
        old = Rows.fetchmany

        def fetch(self, n):
            if self.position:
                raise RuntimeError("partial")
            return old(self, n)

        monkeypatch.setattr(Rows, "fetchmany", fetch)
    elif failure == "cursor_close":
        init = Rows.__init__

        def initialize(self, *a, **kw):
            init(self, *a, **kw, close_error=RuntimeError("close"))

        monkeypatch.setattr(Rows, "__init__", initialize)
    elif failure == "over_bound":
        monkeypatch.setattr(Rows, "fetchmany", lambda self, n: [None] * (n + 1))
    elif failure == "wrong_cursor":
        init = Rows.__init__

        def initialize(self, *a, **kw):
            init(self, *a, **kw)
            self.cursor = None

        monkeypatch.setattr(Rows, "__init__", initialize)
    else:
        monkeypatch.setattr(
            Rows, "close", lambda self: (_ for _ in ()).throw(RuntimeError("result close"))
        )
    rec = Recorder()
    engine = Engine(Fixture(2001), rec, "candidate", 99)
    with no_database(), instrument(rec, engine, detailed=False):
        with pytest.raises((RuntimeError, ValueError, SafetyViolation)):
            with rec.stage("DISCOVERY"):
                run(engine, evidence(tmp_path))
    assert not retrieval_gate(engine.depth_report(), "candidate")


def test_candidate_unbounded_consumption_is_fatal():
    rec = Recorder()
    c = protected(rec)
    with rec.stage("LOAD"):
        result = c.execute(
            synchronization.source.DEPTH_SQL[0],
            dict(source_id=99, gsis_ids=[], espn_ids=[]),
            execution_options=dict(stream_results=True, max_row_buffer=2000),
        )
        try:
            with pytest.raises(SafetyViolation, match="UNBOUNDED"):
                result.all()
        finally:
            result.cursor.close()
            result.close()


@pytest.mark.parametrize("arm", ["original", "candidate"])
def test_wrong_actual_cursor_mode_cannot_pass_retrieval(completed, arm):
    path = completed.paths[0 if arm == "original" else 1]
    from nfl_quant.diagnostics.remediation_profiling.artifacts import read_json

    value = read_json(path / "worker/depth_metrics.json")
    assert retrieval_gate(value, arm)
    value["queries"][0]["cursor_is_server"] = arm == "original"
    value["queries"][0]["cursor_is_client"] = arm == "candidate"
    assert not retrieval_gate(value, arm)
