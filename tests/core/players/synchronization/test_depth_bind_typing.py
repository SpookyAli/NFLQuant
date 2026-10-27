"""Compile real PostgreSQL expanding binds, including empty textual ID sets."""

import pytest
from sqlalchemy import String
from sqlalchemy.dialects import postgresql

from nfl_quant.core.players.synchronization.source import DEPTH_SQL

from .conftest import A, B, crosswalk, plan_for


@pytest.mark.parametrize("statement", DEPTH_SQL, ids=["weekly", "snapshot"])
@pytest.mark.parametrize("gsis_ids,espn_ids", [([], []), ([A], []), ([], ["123"]), ([A], ["123"])])
def test_postgresql_identifier_binds_are_textual(statement, gsis_ids, espn_ids):
    parameters = dict(source_id=1, gsis_ids=gsis_ids, espn_ids=espn_ids)
    bound = statement.params(**parameters)
    compiled = bound.compile(
        dialect=postgresql.dialect(), compile_kwargs={"render_postcompile": True}
    )
    sql = str(compiled)
    assert "CAST(NULL AS INTEGER)" not in sql
    assert compiled.params["source_id"] == 1
    for name, values in (("gsis_ids", gsis_ids), ("espn_ids", espn_ids)):
        bind = compiled.binds[name]
        assert isinstance(bind.type, String) and bind.expanding
        assert bind.value == values
        if values:
            assert compiled.params[f"{name}_1"] == values[0]
            assert f"d.{'gsis_id' if name == 'gsis_ids' else 'espn_id'} IN (%({name}_1)s)" in sql
        else:
            column = "gsis_id" if name == "gsis_ids" else "espn_id"
            assert f"d.{column} IN (SELECT CAST(NULL AS VARCHAR) WHERE 1!=1)" in sql
    assert parameters == dict(source_id=1, gsis_ids=gsis_ids, espn_ids=espn_ids)


def test_direct_and_reverse_parameters_preserve_conflicts_and_determinism(engine):
    engine.inputs["crosswalk"] = [crosswalk(A), crosswalk(B, index=2)]
    first = plan_for(engine)
    calls = [(sql, params) for sql, params in engine.calls if any(sql is s for s in DEPTH_SQL)]
    assert len(calls) == 4
    for index, (sql, params) in enumerate(calls):
        assert sql is DEPTH_SQL[index % 2]
        assert params == dict(source_id=1, gsis_ids=[A], espn_ids=[] if index < 2 else ["123"])
    candidate = first["candidates"][0]
    assert candidate["proposed_action"] == "BLOCK"
    assert {r["gsis_id"] for r in candidate["reverse_crosswalk"]} == {A, B}
    assert candidate["crosswalk_conflicts"] == [
        dict(code="ESPN_HAS_MULTIPLE_GSIS", espn_id="123", gsis_ids=[A, B])
    ]
    second = plan_for(engine)
    assert first["plan_fingerprint"] == second["plan_fingerprint"]
    assert first["snapshot_fingerprint"] == second["snapshot_fingerprint"]
