"""Read-only operational wrappers preserve their reused library contracts."""

from unittest.mock import MagicMock, Mock

import pytest

from nfl_quant.operations import spread_home_margin_weekly as w


def connection():
    engine = MagicMock()
    outer = engine.connect.return_value.__enter__.return_value
    conn = outer.execution_options.return_value
    return engine, outer, conn


def test_prior_week_counts_are_evidence_only():
    engine, outer, conn = connection()
    conn.execute.return_value.mappings.return_value.all.return_value = [
        dict(game_status="final", games=8),
        dict(game_status="scheduled", games=2),
        dict(game_status="postponed", games=1),
    ]
    report = w.load_prior_week_state(engine, 2026, 5)
    assert report == w.PriorWeekState(4, 11, 8, 2, 1)
    outer.execution_options.assert_called_once_with(isolation_level="REPEATABLE READ")
    assert str(conn.execute.call_args_list[0].args[0]) == "SET TRANSACTION READ ONLY"
    assert conn.execute.call_args_list[1].args[1] == dict(season=2026, week=4)
    engine.connect.return_value.__exit__.assert_called_once()
    assert conn.execute.call_count == 2


@pytest.mark.parametrize("week", [0, 1])
def test_boundary_prior_week_has_no_inferred_policy(week):
    engine = Mock()
    assert w.load_prior_week_state(engine, 2026, week) == w.PriorWeekState(None, 0, 0, 0, 0)
    engine.connect.assert_not_called()


def test_matrix_uses_existing_validation_once_in_readonly_snapshot(monkeypatch):
    engine, outer, conn = connection()
    sources, stored = [dict(game_id=1)], [dict(game_id=1)]
    load = Mock(return_value=sources)
    stored_load = Mock(return_value=stored)
    validate = Mock(return_value=[])
    monkeypatch.setattr(w, "load_matrix_sources", load)
    monkeypatch.setattr(w, "load_stored_matrix", stored_load)
    monkeypatch.setattr(w, "validate_matrix", validate)
    report = w.validate_weekly_matrix(engine, [2026])
    assert report == w.MatrixReport(1, 1, ())
    load.assert_called_once_with(conn, season=2026)
    stored_load.assert_called_once_with(conn, season=2026)
    validate.assert_called_once_with(sources, stored)
    outer.execution_options.assert_called_once_with(isolation_level="REPEATABLE READ")
    assert str(conn.execute.call_args.args[0]) == "SET TRANSACTION READ ONLY"
    engine.connect.return_value.__exit__.assert_called_once()
    engine.dispose.assert_not_called()
