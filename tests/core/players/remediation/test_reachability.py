"""Migration-faithful scoped empty-parent proofs and alternate-path refusal."""

import pytest

from nfl_quant.core.players.remediation.dependencies import discover_dependencies

from .conftest import alias, fk, make_manifest
from .coverage_fixtures import CoverageEngine


def analyze(engine, tmp_path):
    engine.protected = engine.readonly = True
    _, manifest = make_manifest(tmp_path)
    return discover_dependencies(
        engine,
        dict(players=[dict(player_id=7), dict(player_id=8)], aliases=[alias("espn", "123")]),
        manifest["dependency_review"],
    )


def member(report):
    return next(
        r
        for r in report["verified_relational_dependencies"]
        if r["constraint_name"] == "fk_pgs_member_version_identity"
    )


def test_zero_scoped_parent_proves_actual_migration_composite_unreachable(tmp_path):
    report = analyze(CoverageEngine(), tmp_path)
    proof = member(report)
    assert proof["coverage_status"] == "PROVEN_UNREACHABLE"
    assert proof["root_identity_scope"]["player_ids"] == [7, 8]
    assert proof["supporting_dependency_refs"] and proof["proof_basis"]
    assert proof["dependency_path"] == [
        [
            "core.player",
            "core.player_game_stats_version",
            "core.player_game_stats_publication_member",
        ]
    ]
    assert "fk_pgs_member_version_identity" not in report["unresolved_dependency_surfaces"]
    direct = next(
        r
        for r in report["verified_relational_dependencies"]
        if r["referencing_table"] == "player_game_stats_version"
    )
    assert direct["counts"] == [
        dict(target_id=7, matching_rows=0),
        dict(target_id=8, matching_rows=0),
    ]


@pytest.mark.parametrize(
    "change",
    [
        "nonempty",
        "second_root",
        "alternate",
        "cycle",
        "self",
        "unvalidated",
        "query",
        "changed_fk",
        "unknown_parent",
        "visibility",
    ],
)
def test_all_paths_and_visibility_are_required(tmp_path, monkeypatch, change):
    engine = CoverageEngine()
    if change in {"nonempty", "second_root"}:
        engine.relation_counts["core.player_game_stats_version"] = {
            7 if change == "nonempty" else 8: 1
        }
    elif change == "alternate":
        engine.catalog.append(fk("player_game_stats_version", column="unexpected_player_id"))
    elif change in {"cycle", "self"}:
        row = fk("player_game_stats_version")
        row.update(
            referenced_table="player_game_stats_publication_member"
            if change == "cycle"
            else "player_game_stats_version"
        )
        engine.catalog.append(row)
    elif change == "unvalidated":
        engine.catalog[-1]["constraint_validated"] = False
    elif change == "query":
        engine.fail = 'FROM "core"."player_game_stats_version"'
    elif change == "changed_fk":
        engine.catalog[-1]["referenced_columns"] = ["unexpected"]
    elif change == "unknown_parent":
        engine.catalog.append(fk("player_game_stats_version", column="new_role"))
    else:
        original = engine.execute

        def execute(statement, parameters=None):
            result = original(statement, parameters)
            if "c.relrowsecurity" in str(statement):
                result.scalar = 1
            return result

        monkeypatch.setattr(engine, "execute", execute)
    report = analyze(engine, tmp_path)
    assert member(report)["coverage_status"] != "PROVEN_UNREACHABLE"
    assert report["unresolved_dependency_surfaces"]


@pytest.mark.parametrize("count", [0, 1])
def test_alternate_path_into_member_is_part_of_the_same_proof(tmp_path, count):
    engine = CoverageEngine()
    engine.catalog.append(
        fk("player_game_stats_publication_member", target="player_external_id", column="alias_id")
    )
    engine.relation_counts["core.player_game_stats_publication_member"] = {1: count}
    result = member(analyze(engine, tmp_path))
    assert (result["coverage_status"] == "PROVEN_UNREACHABLE") == (count == 0)
    if count == 0:
        assert len(result["supporting_dependency_refs"]) == 2


def test_same_constraint_name_on_another_relation_is_not_waived(tmp_path):
    engine = CoverageEngine()
    other = dict(engine.catalog[-1], referencing_table="unexpected_member")
    engine.catalog.append(other)
    report = analyze(engine, tmp_path)
    assert (
        "core.unexpected_member.fk_pgs_member_version_identity"
        in report["unresolved_dependency_surfaces"]
    )


def test_missing_expected_member_fk_is_unknown_not_absent_dependency(tmp_path):
    engine = CoverageEngine()
    engine.catalog.pop()
    report = analyze(engine, tmp_path)
    assert (
        "baseline_fk_missing:core.player_game_stats_publication_member.version_identity"
        in report["unresolved_dependency_surfaces"]
    )


def test_alias_owner_is_counted_even_if_missing_from_player_inventory(tmp_path):
    engine = CoverageEngine()
    engine.protected = engine.readonly = True
    engine.relation_counts["core.player_game_stats_version"] = {8: 1}
    _, manifest = make_manifest(tmp_path)
    report = discover_dependencies(
        engine,
        dict(players=[dict(player_id=7)], aliases=[alias("espn", "123", player_id=8)]),
        manifest["dependency_review"],
    )
    assert member(report)["coverage_status"] != "PROVEN_UNREACHABLE"
    direct = next(
        r
        for r in report["verified_relational_dependencies"]
        if r["referencing_table"] == "player_game_stats_version"
    )
    assert direct["counts"] == [
        dict(target_id=7, matching_rows=0),
        dict(target_id=8, matching_rows=1),
    ]
