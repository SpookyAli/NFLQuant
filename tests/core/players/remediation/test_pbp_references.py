"""Version/field/play distinctions and fail-closed stored PBP surface coverage."""

import copy

import pytest
from sqlalchemy.dialects import postgresql

from nfl_quant.core.players.remediation import pbp_references as module
from nfl_quant.ingestion.nflverse.pbp_identity_contract import FIELDS

from .conftest import A, B
from .coverage_fixtures import CoverageEngine, pbp_row


def inspect(engine, ids=None):
    engine.protected = engine.readonly = True
    return module.inspect_pbp(engine, 1, {A} if ids is None else ids, [2024])


def test_multiple_fields_versions_and_derived_event_values_remain_distinct():
    engine = CoverageEngine()
    payload = dict.fromkeys(FIELDS) | {
        "passer_player_id": A,
        "receiver_player_id": A,
        "rusher_id": B,
    }
    engine.pbp_rows = [pbp_row(1, payload), pbp_row(2, payload, eligible=False)]
    report = inspect(engine, {A, B})
    assert report["coverage_status"] == "INSPECTED"
    counts = report["counts"]
    assert counts["matching_field_occurrences"] == 6
    assert counts["matching_event_field_occurrences"] == 4
    assert counts["matching_derived_field_occurrences"] == 2
    assert counts["matching_raw_versions"] == 2 and counts["matching_distinct_plays"] == 1
    assert counts["eligible_run_versions"] == counts["noneligible_run_versions"] == 1
    assert len(report["source_references"]) == 6
    assert report["field_states"]["lateral_sack_player_id"] == {"NULL": 2}


def test_legacy_exact_match_and_count_preservation():
    engine = CoverageEngine()
    engine.pbp_rows[0]["raw_payload"]["passer_player_id"] = " legacy-01 "
    report = inspect(engine, {" legacy-01 "})
    assert report["coverage_status"] == "INSPECTED"
    assert report["source_references"][0]["identifier_value"] == " legacy-01 "


@pytest.mark.parametrize(
    "change,code",
    [
        ("missing", "PBP_MISSING"),
        ("numeric", "PBP_INVALID_TYPE"),
        ("object", "PBP_UNSUPPORTED_COMPLEX_VALUE"),
        ("array", "PBP_UNSUPPORTED_COMPLEX_VALUE"),
        ("unknown", "PBP_SCHEMA_DRIFT"),
        ("empty", "PBP_EMPTY"),
        ("nonstandard", "PBP_UNREVIEWED_NONSTANDARD_IDENTIFIER"),
        ("non_object", "PBP_NON_OBJECT_PAYLOAD"),
        ("nested", "PBP_COMPLEX_STRUCTURE"),
        ("season", "PBP_REQUIRED_SEASON_MISSING"),
        ("query", "PBP_QUERY_FAILED"),
    ],
)
def test_coverage_failures(change, code):
    engine = CoverageEngine()
    payload = engine.pbp_rows[0]["raw_payload"]
    if change == "missing":
        del payload["passer_player_id"]
    elif change == "numeric":
        payload["passer_player_id"] = 1
    elif change == "object":
        payload["passer_player_id"] = {}
    elif change == "array":
        payload["passer_player_id"] = [A]
    elif change == "unknown":
        payload["other_player_id"] = A
    elif change == "empty":
        payload["passer_player_id"] = ""
    elif change == "nonstandard":
        payload["passer_player_id"] = "unreviewed|multiple"
    elif change == "non_object":
        engine.pbp_rows[0]["raw_payload"] = []
    elif change == "nested":
        payload["nested"] = {"player_id": A}
    elif change == "season":
        engine.pbp_rows[0]["season"] = 2025
    else:
        engine.fail = "raw.nflverse_pbp"
    report = inspect(engine)
    assert report["coverage_status"] == "UNKNOWN" and code in report["diagnostics"]


@pytest.mark.parametrize("limit", ["MAX_RAW_VERSIONS", "MAX_MATCH_REFERENCES"])
def test_bounded_partial_results_do_not_claim_complete(monkeypatch, limit):
    engine = CoverageEngine()
    monkeypatch.setattr(module, limit, 0)
    assert not inspect(engine)["complete"]


def test_matching_evidence_changed_with_same_counts_changes_fingerprint():
    engine = CoverageEngine()
    first = inspect(engine)
    engine.pbp_rows[0]["source_record_hash"] = "f" * 64
    second = inspect(engine)
    assert first["counts"] == second["counts"]
    assert first["matching_evidence_fingerprint"] != second["matching_evidence_fingerprint"]


def test_typed_bound_registry_and_batched_sql_no_substring_or_latest_logic():
    sql = str(
        module.SCAN_SQL.params(fields=list(FIELDS), source_id=1, after=0, batch_size=2).compile(
            dialect=postgresql.dialect(), compile_kwargs={"render_postcompile": True}
        )
    )
    assert "jsonb_each" in sql and "d.raw_pbp_id>" in sql and "LIMIT" in sql
    assert "LIKE" not in sql and "DISTINCT ON" not in sql
    engine = CoverageEngine()
    saved = copy.deepcopy(engine.pbp_rows)
    inspect(engine)
    assert engine.pbp_rows == saved
