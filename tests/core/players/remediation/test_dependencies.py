"""Exact dependency counts, unknown structures and query failures remain blockers."""

import pytest

from nfl_quant.core.players.remediation.dependencies import discover_dependencies, raw_references

from .conftest import alias, fk, make_manifest


def scope():
    return dict(players=[dict(player_id=7)], aliases=[alias("espn", "123")])


@pytest.mark.parametrize("count", [0, 3])
def test_exact_per_player_and_alias_counts(engine, tmp_path, count):
    engine.protected = engine.readonly = True
    engine.counts = {7: count, 1: count}
    engine.catalog.append(fk("alias_consumer", target="player_external_id", column="alias_id"))
    _, manifest = make_manifest(tmp_path)
    result = discover_dependencies(engine, scope(), manifest["dependency_review"])
    rows = result["verified_relational_dependencies"]
    assert {r["category"] for r in rows} == {
        "identity_dependency_rows",
        "functional_dependency_rows",
        "alias_dependency_rows",
    }
    assert all(r["counts"][0]["matching_rows"] == count for r in rows)


@pytest.mark.parametrize("change", ["new", "composite", "invalid", "failure", "indirect", "review"])
def test_unknown_dependency_surfaces_block(engine, tmp_path, change):
    engine.protected = engine.readonly = True
    _, manifest = make_manifest(tmp_path)
    if change == "new":
        engine.catalog.append(fk("new_consumer"))
    elif change == "composite":
        engine.catalog[0]["referencing_columns"] = ["player_id", "other"]
    elif change == "invalid":
        engine.catalog[0]["constraint_validated"] = False
    elif change == "failure":
        engine.fail = 'FROM "core"."player_game_stats_version"'
    elif change == "indirect":
        item = fk("indirect")
        item["referenced_table"] = "player_game_stats_version"
        engine.catalog.append(item)
    else:
        manifest["dependency_review"] = []
    result = discover_dependencies(engine, scope(), manifest["dependency_review"])
    assert result["unresolved_dependency_surfaces"]
    if change in {"composite", "invalid", "indirect"}:
        assert any(
            r.get("diagnostic") == "UNSUPPORTED_DEPENDENCY_STRUCTURE"
            for r in result["verified_relational_dependencies"]
        )


def test_missing_raw_column_is_unknown_not_zero(engine):
    engine.protected = engine.readonly = True
    engine.fail = "d.source_player_id"
    results = raw_references(engine, 1, dict(gsis=["legacy"], espn=["123"]))
    missing = next(r for r in results if r["surface"].endswith("source_player_id"))
    assert missing["coverage_status"] == "UNKNOWN" and missing["matching_rows"] is None
    assert any(
        r["surface"] == "raw.nflverse_pbp.raw_payload" and r["coverage_status"] == "UNKNOWN"
        for r in results
    )


def test_empty_catalog_cannot_establish_zero_dependencies(engine, tmp_path):
    engine.protected = engine.readonly = True
    engine.catalog = []
    _, manifest = make_manifest(tmp_path)
    report = discover_dependencies(engine, scope(), manifest["dependency_review"])
    assert len(report["unresolved_dependency_surfaces"]) == 6


def test_rls_in_additional_schema_cannot_establish_zero_references(engine, tmp_path, monkeypatch):
    engine.protected = engine.readonly = True
    original = engine.execute

    def execute(statement, parameters=None):
        result = original(statement, parameters)
        if "c.relrowsecurity" in str(statement):
            assert "n.nspname IN" not in str(statement)
            result.scalar = 1
        return result

    monkeypatch.setattr(engine, "execute", execute)
    _, manifest = make_manifest(tmp_path)
    report = discover_dependencies(engine, scope(), manifest["dependency_review"])
    assert "row_level_security:unverified" in report["unresolved_dependency_surfaces"]
