"""CRD-F016: compact selected appearances have one version per game/player grain."""

from copy import deepcopy

import pytest

from nfl_quant.core.players.remediation import discover
from nfl_quant.core.players.remediation.discovery_validation import validate_discovery
from nfl_quant.core.players.remediation.plan_contract import PlanValidationError
from nfl_quant.core.players.remediation.plan_validation import validate_plan
from nfl_quant.core.players.remediation.planner import build_plan

from .conftest import A, alias, data, make_manifest, raw
from .coverage_fixtures import CoverageEngine, pbp_row
from .planner_fixtures import integrated_report, rehash


@pytest.mark.parametrize("adjusted_counts", [False, True])
def test_different_raw_ids_cannot_duplicate_a_selected_game_player_grain(tmp_path, adjusted_counts):
    report = integrated_report(tmp_path, appearances=1 if adjusted_counts else 2)
    candidate = report["candidates"][0]
    refs = candidate["source_appearance_refs"]
    if adjusted_counts:
        refs.append(dict(deepcopy(refs[0]), raw_player_stats_id=refs[0]["raw_player_stats_id"] + 1))
        candidate["affected_rows"] += 1
        report["counts"]["source_rows"] += 1
        report["counts"]["unmapped_identified_rows"] += 1
        report["scope_counts"][0]["source_rows"] += 1
        report["scope_counts"][0]["unmapped_rows"] += 1
    else:
        refs[1]["source_game_id"] = refs[0]["source_game_id"]
    assert refs[0]["raw_player_stats_id"] != refs[1]["raw_player_stats_id"]
    rehash(report)
    with pytest.raises(PlanValidationError, match="DUPLICATE_SOURCE_APPEARANCE"):
        build_plan(report)


@pytest.mark.parametrize(
    "scenario,appearances,candidates", [("attachment", 3, 1), ("same_game", 1, 2)]
)
def test_distinct_games_or_players_remain_valid(tmp_path, scenario, appearances, candidates):
    report = integrated_report(tmp_path, scenario, appearances=appearances)
    plan = build_plan(report)
    assert len(plan["candidates"]) == candidates
    assert plan["counts"]["blocked_candidates"] == 0
    validate_plan(plan, report)


def test_valid_multiple_season_selections_preserve_both_appearances(tmp_path):
    engine = CoverageEngine()
    engine.inputs = data([raw(A, season=2024, run=53), raw(A, season=2025, run=54)])
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [alias("espn", "123")]
    engine.pbp_rows.append(dict(pbp_row(2), season=2025, source_game_id="2025_01_A_B"))
    path, _ = make_manifest(tmp_path)
    report = discover(
        engine,
        source_id=1,
        selections=[dict(season=2024, ingestion_run_id=53), dict(season=2025, ingestion_run_id=54)],
        candidate_ids=[A],
        evidence_manifest=path,
    )
    plan = build_plan(report)
    assert plan["candidates"][0]["affected_rows"] == 2
    assert plan["candidates"][0]["action"] == "ATTACH_VERIFIED_GSIS"
    validate_plan(plan, report)


def test_observation_membership_rejection_is_retained_for_distinct_game_grains(tmp_path):
    report = integrated_report(tmp_path, appearances=2)
    refs = report["candidates"][0]["source_appearance_refs"]
    refs[1]["raw_player_stats_id"] = refs[0]["raw_player_stats_id"]
    assert refs[0]["source_game_id"] != refs[1]["source_game_id"]
    rehash(report)
    with pytest.raises(PlanValidationError, match="INVALID_DISCOVERY"):
        validate_discovery(report)
