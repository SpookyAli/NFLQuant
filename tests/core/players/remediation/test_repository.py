"""Actual PostgreSQL typed empty bindings and exact alias inventory."""

import pytest
from sqlalchemy.dialects import postgresql

from nfl_quant.core.players.remediation import repository

from .conftest import A, alias


@pytest.mark.parametrize("gsis,espn", [([], []), ([A], []), ([], ["123"]), ([A], ["123"])])
def test_typed_identifier_compilation(gsis, espn):
    compiled = repository.ALIASES.params(gsis_ids=gsis, espn_ids=espn, player_ids=[]).compile(
        dialect=postgresql.dialect(), compile_kwargs={"render_postcompile": True}
    )
    sql = str(compiled)
    for name, values in (("gsis_ids", gsis), ("espn_ids", espn)):
        if not values:
            assert "SELECT CAST(NULL AS VARCHAR) WHERE 1!=1" in sql
        else:
            assert compiled.params[f"{name}_1"] == values[0]


def test_alias_inventory_includes_other_namespaces(engine):
    engine.protected = engine.readonly = True
    engine.inputs["mappings"] = [alias("espn", "123"), alias("gsis", "legacy", index=2)]
    found = repository.aliases(engine, dict(gsis=[], espn=["123"]), [7])
    assert {r["external_id"] for r in found} == {"123", "legacy"}
    assert all(
        set(r) == {"player_external_id", "player_id", "namespace", "external_id", "created_at"}
        for r in found
    )
