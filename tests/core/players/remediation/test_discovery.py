"""One read-only snapshot, compact report, reconciliation and semantic fingerprints."""

import copy
import json
import socket

import pytest

from nfl_quant.core.players.identity import PlayerStore
from nfl_quant.core.players.remediation import discover
from nfl_quant.core.players.remediation.contracts import DiscoveryError
from nfl_quant.ingestion.nflverse.player_stats_contract import adapt_player_stats

from .conftest import (
    A,
    B,
    ReadEngine,
    UnsafeOperation,
    alias,
    crosswalk,
    data,
    make_manifest,
    raw,
    save,
)


def run(engine, path, candidates=None):
    return discover(
        engine,
        source_id=1,
        selections=[dict(season=2024, ingestion_run_id=53)],
        candidate_ids=[A] if candidates is None else candidates,
        evidence_manifest=path,
    )


def test_readonly_protections_and_safety(engine, evidence_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise UnsafeOperation("Unexpected write/network/lock")

    monkeypatch.setattr(PlayerStore, "__init__", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    saved = copy.deepcopy(engine.inputs)
    report = run(engine, evidence_path)
    assert engine.options == [dict(isolation_level="REPEATABLE READ")]
    assert engine.inputs == saved and not engine.audits and engine.closed
    sql = [" ".join(str(s).split()) for s, _ in engine.calls]
    assert sql[:5] == [
        "SET TRANSACTION READ ONLY",
        "SET LOCAL statement_timeout = '15s'",
        "SET LOCAL lock_timeout = '2s'",
        "SHOW transaction_read_only",
        "SHOW transaction_isolation",
    ]
    assert all(not value for value in report["safety"].values())
    assert report["counts"]["source_rows"] == 1
    assert report["candidates"][0]["operationally_authorized"] is False
    assert "raw.nflverse_pbp.raw_payload" in report["coverage"]["unresolved_dependency_surfaces"]


@pytest.mark.parametrize(
    "mutation", ["failed", "partial", "membership", "hash", "unknown", "duplicate"]
)
def test_source_failures(engine, evidence_path, mutation):
    candidates = [A]
    if mutation in {"failed", "partial"}:
        engine.inputs["runs"][0]["status"] = mutation
    elif mutation == "membership":
        engine.inputs["runs"][0]["records_extracted"] = 2
    elif mutation == "hash":
        engine.inputs["rows"][0]["source_record_hash"] = "f" * 64
    elif mutation == "unknown":
        candidates = [B]
    else:
        candidates = [A, A]
    with pytest.raises(DiscoveryError):
        run(engine, evidence_path, candidates)


def test_signed_zero_and_scope_reconciliation(evidence_path):
    row = raw()
    row.update(
        adapt_player_stats(
            dict(row["raw_payload"], racr=-0.0),
            source_partition_season=2024,
            observed_at=row["first_observed_at"],
        )
    )
    row["raw_payload"]["racr"] = 0.0
    engine = ReadEngine(data([row, raw(B, 2), raw(None, 3)]))
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [alias("gsis", B)]
    report = run(engine, evidence_path)
    counts = report["counts"]
    assert (
        counts["source_rows"]
        == counts["mapped_identified_rows"]
        + counts["unmapped_identified_rows"]
        + counts["anonymous_rows"]
        == 3
    )
    assert counts["signed_zero_compatibility_rows"] == 1
    assert counts["selected_candidates"] == 1 and counts["anonymous_rows"] == 1


def test_global_game_team_failure_blocks_every_candidate(engine, evidence_path):
    engine.inputs["games"] = []
    report = run(engine, evidence_path)
    assert report["diagnostics"]
    assert "SOURCE_INTEGRITY_FAILURE" in report["candidates"][0]["blocking_reason_codes"]


def test_deterministic_fingerprints_ignore_order_and_report_clock(engine, evidence_path):
    engine.inputs["crosswalk"] = [crosswalk(A), crosswalk(B, index=2)]
    first = run(engine, evidence_path)
    engine.inputs["crosswalk"].reverse()
    second = run(engine, evidence_path)
    assert first["discovery_fingerprint"] == second["discovery_fingerprint"]
    assert first["created_at"] != second["created_at"]


@pytest.mark.parametrize(
    "change", ["alias", "dependency_count", "dependency_definition", "reverse"]
)
def test_relevant_changes_alter_fingerprint(engine, evidence_path, change):
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [alias("espn", "123")]
    engine.inputs["crosswalk"] = [crosswalk(A)]
    first = run(engine, evidence_path)
    if change == "alias":
        engine.inputs["mappings"].append(alias("gsis", "legacy", index=2))
    elif change == "dependency_count":
        engine.counts[7] = 4
    elif change == "dependency_definition":
        engine.catalog[0]["constraint_definition"] += " DEFERRABLE"
    else:
        engine.inputs["crosswalk"].append(crosswalk(B, index=2))
    assert run(engine, evidence_path)["discovery_fingerprint"] != first["discovery_fingerprint"]


def test_compact_output_does_not_embed_unrelated_raw_evidence(evidence_path):
    first = run(ReadEngine(), evidence_path)
    rows = [raw()] + [raw(B, index=i) for i in range(2, 102)]
    second = run(ReadEngine(data(rows)), evidence_path)
    assert len(second["candidates"][0]["source_appearance_refs"]) == 1
    assert '"raw_payload":' not in json.dumps(second)
    assert len(json.dumps(second)) < len(json.dumps(first)) + 1000


def test_repeated_claims_do_not_embed_the_same_record_projection(tmp_path):
    marker = "UNIQUE-SYNTHETIC-DESCRIPTION-" * 50
    path, manifest = make_manifest(tmp_path, records=[dict(gsis_id=A, espn_id="123", note=marker)])
    base = manifest["claims"][0]
    manifest["claims"] = [dict(base, claim_id=f"claim-{i}") for i in range(20)]
    save(path, manifest)
    report = run(ReadEngine(), path)
    assert len(report["evidence_inventory"]["records"]) == 1
    assert json.dumps(report).count(marker) == 1


def test_evidence_location_not_part_of_fingerprint(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    p1, _ = make_manifest(first)
    p2, _ = make_manifest(second)
    assert (
        run(ReadEngine(), p1)["discovery_fingerprint"]
        == run(ReadEngine(), p2)["discovery_fingerprint"]
    )


@pytest.mark.parametrize(
    "setting,value", [("transaction_read_only", "off"), ("transaction_isolation", "read committed")]
)
def test_missing_transaction_protection_is_fatal(
    engine, evidence_path, monkeypatch, setting, value
):
    original = engine.execute

    def execute(statement, parameters=None):
        result = original(statement, parameters)
        if str(statement) == "SHOW " + setting:
            result.scalar = value
        return result

    monkeypatch.setattr(engine, "execute", execute)
    with pytest.raises(DiscoveryError, match="SOURCE_INTEGRITY_FAILURE"):
        run(engine, evidence_path)
    assert not any("FROM raw." in str(s) for s, _ in engine.calls)
