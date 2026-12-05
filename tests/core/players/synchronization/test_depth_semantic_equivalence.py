"""Full outputs compared against checksum-bound original source, never a rewritten oracle."""

import ast
import copy
import subprocess
import sys
from pathlib import Path

import pytest
from remediation.conftest import make_manifest
from remediation.coverage_fixtures import CoverageEngine

from nfl_quant.core.players.remediation import discovery
from nfl_quant.core.players.remediation.discovery_validation import validate_discovery
from nfl_quant.core.players.synchronization import plan, source
from nfl_quant.ingestion.nflverse.player_stats_contract import adapt_player_stats

from .conftest import A, B, Engine, crosswalk, data, raw, selected
from .test_depth_materialization import snapshot


@pytest.mark.parametrize(
    "scenario",
    ["empty_depth", "mixed", "anonymous", "ownership", "global_diagnostic", "signed_zero"],
)
def test_complete_inputs_and_filtered_unfiltered_plans(original_source, scenario):
    corpus = data([raw(), raw(B, index=2), raw(None, index=3)])
    if scenario == "mixed":
        corpus = data([raw(), raw(B, index=2, season=2025, run=54)])
    if scenario != "empty_depth":
        corpus["crosswalk"] = [crosswalk(), crosswalk(B, index=99), snapshot(index=1)]
    if scenario == "anonymous":
        corpus = data([raw(None)])
    if scenario == "ownership":
        corpus["players"] = [7]
        corpus["mappings"] = [
            dict(namespace="espn", external_id="123", player_id=7),
            dict(namespace="gsis", external_id=B, player_id=7),
        ]
    if scenario == "global_diagnostic":
        corpus["games"][0]["home_team_id"] = 999
    if scenario == "signed_zero":
        row = corpus["rows"][0]
        row.update(
            adapt_player_stats(
                dict(row["raw_payload"], racr=-0.0),
                source_partition_season=2024,
                observed_at=row["first_observed_at"],
            )
        )
        row["raw_payload"]["racr"] = 0.0
    engines = [Engine(copy.deepcopy(corpus), source_module=m) for m in (original_source, source)]
    inputs = [
        m.load_inputs(e, 1, selected(e))
        for m, e in zip((original_source, source), engines, strict=True)
    ]
    assert inputs[0] == inputs[1]
    if scenario == "signed_zero":
        assert inputs[1]["signed_zero_compatibility_rows"] == 1
    for candidate_filter in (None, [A]) if scenario != "anonymous" else (None,):
        plans = [plan.build_plan(value, candidate_filter) for value in inputs]
        assert plans[0]["snapshot"] == plans[1]["snapshot"]
        assert plans[0]["snapshot_fingerprint"] == plans[1]["snapshot_fingerprint"]
        assert plans[0]["plan_fingerprint"] == plans[1]["plan_fingerprint"]
        for value in plans:
            value.pop("created_at")
        assert plans[0] == plans[1]
    assert sys.modules[source.__name__] is source
    assert original_source.__name__ not in sys.modules


@pytest.mark.parametrize("with_depth", [False, True])
def test_entire_discovery_coverage_safety_and_fingerprints(
    original_source, tmp_path, monkeypatch, with_depth
):
    manifest, _ = make_manifest(tmp_path)
    reports = []
    imported_loader = discovery.load_inputs
    for module in (original_source, source):
        engine = CoverageEngine()
        if with_depth:
            engine.inputs["crosswalk"] = [crosswalk()]

        def load(connection, source_id, selections, module=module):
            previous = connection.source_module
            connection.source_module = module
            try:
                return module.load_inputs(connection, source_id, selections)
            finally:
                connection.source_module = previous

        with monkeypatch.context() as patch:
            patch.setattr(discovery, "load_inputs", load)
            report = discovery.discover(
                engine,
                source_id=1,
                selections=[dict(season=2024, ingestion_run_id=53)],
                candidate_ids=[A],
                evidence_manifest=manifest,
            )
        validate_discovery(report)
        assert all(not value for value in report["safety"].values())
        report.pop("created_at")
        reports.append(report)
    assert reports[0] == reports[1]
    assert discovery.load_inputs is imported_loader


def test_sql_binds_and_non_depth_loader_logic_remain_exact(original_source):
    old = ast.parse(subprocess.check_output(["git", "show", original_source.__file__]).decode())
    new = ast.parse(Path(source.__file__).read_text("utf-8"))

    def definitions(tree):
        return {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}

    old_defs, new_defs = definitions(old), definitions(new)
    for name in (
        "depth_sql",
        "positive",
        "selections_checked",
        "run_seasons",
        "verify_player_stats_raw",
    ):
        assert ast.dump(old_defs[name]) == ast.dump(new_defs[name])
    old_body, new_body = old_defs["load_inputs"].body, new_defs["load_inputs"].body

    def index(body, variable):
        return next(
            i
            for i, n in enumerate(body)
            if isinstance(n, ast.Assign)
            and isinstance(n.targets[0], ast.Name)
            and n.targets[0].id == variable
        )

    assert [ast.dump(n) for n in old_body[: index(old_body, "direct")]] == [
        ast.dump(n) for n in new_body[: index(new_body, "crosswalk")]
    ]
    assert [ast.dump(n) for n in old_body[index(old_body, "games") :]] == [
        ast.dump(n) for n in new_body[index(new_body, "games") :]
    ]
    for old_statement, new_statement in zip(
        original_source.DEPTH_SQL, source.DEPTH_SQL, strict=True
    ):
        assert str(old_statement) == str(new_statement)
    old_assignments = {
        n.targets[0].id: ast.dump(n)
        for n in old.body
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
    }
    new_assignments = {
        n.targets[0].id: ast.dump(n)
        for n in new.body
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
    }
    assert all(new_assignments[k] == v for k, v in old_assignments.items())
