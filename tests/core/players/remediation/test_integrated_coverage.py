"""Real orchestration positive eligibility and fail-closed coverage boundaries."""

import pytest

from nfl_quant.core.players.remediation import discover
from nfl_quant.core.players.remediation import evidence as evidence_module
from nfl_quant.core.players.remediation.contracts import DiscoveryError

from .conftest import A, alias, fk, make_manifest
from .coverage_fixtures import CoverageEngine, pbp_row
from .test_evidence_semantics import correction, split_fixture


def run(engine, path):
    return discover(
        engine,
        source_id=1,
        selections=[dict(season=2024, ingestion_run_id=53)],
        candidate_ids=[A],
        evidence_manifest=path,
    )


def attachment(tmp_path):
    engine = CoverageEngine()
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [alias("espn", "123")]
    path, _ = make_manifest(tmp_path)
    return engine, path


@pytest.mark.parametrize(
    "scenario,expected",
    [
        ("onboarding", "ROUTE_TO_SYNCHRONIZATION"),
        ("attachment", "POTENTIAL_ATTACH_VERIFIED_GSIS"),
        ("split", "POTENTIAL_SPLIT_MISLINKED_IDENTITY"),
        ("resolved", "NO_OP"),
    ],
)
def test_integrated_positive_dispositions(tmp_path, scenario, expected):
    engine, path = attachment(tmp_path)
    if scenario == "onboarding":
        engine.inputs["players"], engine.inputs["mappings"] = [], []
        path, _ = make_manifest(
            tmp_path,
            claim_type="NO_ADDITIONAL_IDENTITY_CONFLICT_FOUND",
            records=[
                dict(
                    gsis_id=A,
                    investigation_complete=True,
                    no_additional_identity_conflict_found=True,
                )
            ],
        )
    elif scenario == "split":
        engine.inputs["mappings"].append(alias("gsis", "legacy", index=2))
        path, _ = split_fixture(tmp_path)
    elif scenario == "resolved":
        engine.inputs["mappings"].append(alias("gsis", A, index=2))
    report = run(engine, path)
    candidate = report["candidates"][0]
    assert candidate["disposition"] == expected
    assert not candidate["blocking_reason_codes"]
    assert candidate["requires_operator_review"] and not candidate["operationally_authorized"]
    assert any(
        r["coverage_status"] == "PROVEN_UNREACHABLE"
        for r in report["coverage"]["verified_relational_dependencies"]
    )
    assert not report["coverage"]["unresolved_dependency_surfaces"]
    assert all(not v for v in report["safety"].values())
    assert run(engine, path)["discovery_fingerprint"] == report["discovery_fingerprint"]


@pytest.mark.parametrize(
    "change",
    [
        "functional",
        "alias",
        "reachable_composite",
        "alternate_path",
        "unvalidated",
        "dependency_failure",
        "pbp_drift",
        "pbp_missing",
        "pbp_numeric",
        "truncated",
        "hidden_reverse",
        "inverted",
        "negative",
        "duplicate_record",
        "source",
    ],
)
def test_integrated_negative_scenarios(tmp_path, monkeypatch, change):
    engine, path = attachment(tmp_path)
    if change in {"functional", "reachable_composite"}:
        engine.relation_counts["core.player_game_stats_version"] = {7: 1}
    elif change == "alias":
        engine.catalog.append(fk("alias_consumer", target="player_external_id", column="alias_id"))
        engine.relation_counts["core.alias_consumer"] = {1: 1}
    elif change == "alternate_path":
        engine.catalog.append(fk("player_game_stats_version", column="unknown_role"))
    elif change == "unvalidated":
        engine.catalog[-1]["constraint_validated"] = False
    elif change == "dependency_failure":
        engine.fail = 'FROM "core"."player_game_stats_version"'
    elif change == "pbp_drift":
        engine.pbp_rows[0]["raw_payload"]["new_player_id"] = A
    elif change == "pbp_missing":
        engine.pbp_rows = []
    elif change == "pbp_numeric":
        engine.pbp_rows[0]["raw_payload"]["passer_player_id"] = 123
    elif change in {"truncated", "hidden_reverse"}:
        path, _ = make_manifest(
            tmp_path,
            records=[dict(gsis_id=A, espn_id="123"), dict(gsis_id="00-0000002", espn_id="123")],
        )
        if change == "truncated":
            monkeypatch.setattr(evidence_module, "MAX_RECORDS_SCANNED", 1)
    elif change == "inverted":
        engine.inputs["mappings"].append(alias("gsis", "legacy", index=2))
        path, _ = split_fixture(
            tmp_path,
            [
                dict(gsis_id=A, espn_id="123"),
                correction(
                    historical_gsis_id=A, pending_gsis_id="legacy", corrected_gsis_id="legacy"
                ),
            ],
        )
    elif change == "negative":
        path, _ = make_manifest(
            tmp_path,
            records=[
                dict(gsis_id=A, espn_id="123"),
                dict(
                    gsis_id=A,
                    investigation_complete=True,
                    no_additional_identity_conflict_found=False,
                ),
            ],
        )
    elif change == "duplicate_record":
        engine.inputs["mappings"].append(alias("gsis", "legacy", index=2))
        row = dict(correction(), gsis_id=A)
        path, _ = split_fixture(tmp_path, [row, dict(row)], indexes=(0, 1, 1))
    else:
        engine.inputs["games"] = []
    try:
        report = run(engine, path)
    except DiscoveryError:
        assert change == "truncated"
    else:
        candidate = report["candidates"][0]
        assert candidate["disposition"] == "BLOCK" and candidate["blocking_reason_codes"]
        assert not candidate["operationally_authorized"]


def test_dependency_proof_and_pbp_source_changes_affect_fingerprint(tmp_path):
    engine, path = attachment(tmp_path)
    first = run(engine, path)
    engine.pbp_rows[0]["source_record_hash"] = "f" * 64
    second = run(engine, path)
    assert first["dependency_fingerprint"] != second["dependency_fingerprint"]
    engine.relation_counts["core.player_game_stats_version"] = {7: 1}
    assert run(engine, path)["dependency_fingerprint"] != second["dependency_fingerprint"]


def test_integrated_uncited_directional_incomplete_investigation_blocks(tmp_path):
    engine, _ = attachment(tmp_path)
    engine.inputs["mappings"].append(alias("gsis", "legacy", index=2))
    path, _ = split_fixture(
        tmp_path,
        [dict(gsis_id=A, espn_id="123"), correction(), correction(investigation_complete=False)],
    )
    candidate = run(engine, path)["candidates"][0]
    assert candidate["disposition"] == "BLOCK"
    assert "EVIDENCE_SCOPE_INCOMPLETE" in candidate["blocking_reason_codes"]


def test_integrated_matching_eligibility_swap_changes_discovery_fingerprints(tmp_path):
    engine, path = attachment(tmp_path)
    engine.pbp_rows = [pbp_row(1), pbp_row(2, eligible=False)]
    first = run(engine, path)
    engine.pbp_rows[0]["eligible_run"], engine.pbp_rows[1]["eligible_run"] = False, True
    second = run(engine, path)
    assert first["dependency_fingerprint"] != second["dependency_fingerprint"]
    assert first["discovery_fingerprint"] != second["discovery_fingerprint"]
