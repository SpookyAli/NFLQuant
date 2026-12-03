"""Connected scope expands through external IDs and aliases, not only RAW candidates."""

import pytest

from nfl_quant.core.players.remediation import crosswalk as module
from nfl_quant.core.players.remediation.contracts import DiscoveryError

from .conftest import A, B, alias, crosswalk


def prepare(engine):
    engine.protected = engine.readonly = True
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [alias("espn", "123"), alias("gsis", "legacy", index=2)]
    engine.inputs["crosswalk"] = [crosswalk(A), crosswalk(B, index=2), crosswalk(B, "456", 3)]


def test_external_espn_seed_expands_transitive_scope(engine):
    prepare(engine)
    scope = module.investigate(engine, 1, dict(gsis=[], espn=["123"]))
    assert scope["complete"]
    assert scope["identifiers"] == dict(gsis=sorted([A, B, "legacy"]), espn=["123", "456"])
    assert len(scope["records"]) == 3 and len(scope["aliases"]) == 2


def test_scope_limit_is_explicit_blocker(engine, monkeypatch):
    prepare(engine)
    monkeypatch.setattr(module, "MAX_IDENTIFIERS", 1)
    result = module.investigate(engine, 1, dict(gsis=[A], espn=["123"]))
    assert not result["complete"] and result["diagnostics"] == ["CROSSWALK_SCOPE_INCOMPLETE"]


def test_bad_crosswalk_hash_is_fatal(engine):
    prepare(engine)
    engine.inputs["crosswalk"][0]["source_record_hash"] = "f" * 64
    with pytest.raises(DiscoveryError, match="SOURCE_INTEGRITY_FAILURE"):
        module.investigate(engine, 1, dict(gsis=[A], espn=[]))


def test_owner_inventory_limit_does_not_claim_complete_scope(engine, monkeypatch):
    prepare(engine)
    original = module.repository.bounded

    def bounded(connection, statement, params):
        if statement is module.repository.PLAYERS:
            raise DiscoveryError("CROSSWALK_SCOPE_INCOMPLETE")
        return original(connection, statement, params)

    monkeypatch.setattr(module.repository, "bounded", bounded)
    result = module.investigate(engine, 1, dict(gsis=[A], espn=[]))
    assert not result["complete"] and "CROSSWALK_SCOPE_INCOMPLETE" in result["diagnostics"]
