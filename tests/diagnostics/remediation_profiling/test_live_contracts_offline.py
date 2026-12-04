"""Future live safety configuration verified with fakes, never an operational engine."""

from types import SimpleNamespace

import pytest

from nfl_quant.diagnostics.remediation_profiling.artifacts import DiagnosticError
from nfl_quant.diagnostics.remediation_profiling.metrics import Recorder
from nfl_quant.diagnostics.remediation_profiling.sql import SafetyViolation, live_engine


def test_driver_readonly_and_repeatable_read_are_set_before_connect(monkeypatch):
    from sqlalchemy import event

    from nfl_quant.config import settings
    from nfl_quant.db import engine

    calls, listeners = [], []
    fake = SimpleNamespace(
        dialect=SimpleNamespace(name="postgresql", driver="psycopg"),
        execution_options=lambda **kw: calls.append(kw) or fake,
    )
    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(sql_echo=False))
    monkeypatch.setattr(engine, "build_engine", lambda config: fake)

    def listens_for(owner, name):
        assert owner is fake and name == "before_cursor_execute"
        return lambda listener: listeners.append(listener) or listener

    monkeypatch.setattr(event, "listens_for", listens_for)
    owner, proxy = live_engine(Recorder())
    assert owner is fake and proxy.value is fake
    assert calls == [dict(isolation_level="REPEATABLE READ", postgresql_readonly=True)]
    for forbidden in (
        "DELETE FROM core.player",
        "SELECT pg_advisory_xact_lock(1)",
        "SELECT * FROM core.player FOR UPDATE",
        "VACUUM",
        "EXPLAIN ANALYZE SELECT 1",
    ):
        with pytest.raises(SafetyViolation, match="DRIVER_SQL_REJECTED"):
            listeners[0](None, None, forbidden, None, None, False)


def test_sql_echo_rejected_before_engine_construction(monkeypatch):
    from nfl_quant.config import settings
    from nfl_quant.db import engine

    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(sql_echo=True))

    def forbidden(*args):
        pytest.fail("engine must not be constructed")

    monkeypatch.setattr(engine, "build_engine", forbidden)
    with pytest.raises(DiagnosticError, match="SQL_ECHO_MUST_BE_DISABLED"):
        live_engine(Recorder())


@pytest.mark.parametrize("driver", ["psycopg2", "asyncpg", "unknown"])
def test_unsupported_driver_is_fail_closed(monkeypatch, driver):
    from nfl_quant.config import settings
    from nfl_quant.db import engine

    calls = []
    fake = SimpleNamespace(
        dialect=SimpleNamespace(name="postgresql", driver=driver),
        dispose=lambda: calls.append("disposed"),
    )
    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(sql_echo=False))
    monkeypatch.setattr(engine, "build_engine", lambda config: fake)
    with pytest.raises(DiagnosticError, match="SESSION_READONLY_DRIVER_UNSUPPORTED"):
        live_engine(Recorder())
    assert calls == ["disposed"]
