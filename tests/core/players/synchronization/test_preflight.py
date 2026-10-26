"""Pinned eligibility, trusted ID evidence, historical fixtures and read-only guarantees."""

import copy

import pytest

from nfl_quant.core.players.synchronization import plan, source

from .conftest import A, B, Engine, crosswalk, data, plan_for, raw


def test_default_preflight_is_readonly_deterministic_and_no_lock(engine):
    before = copy.deepcopy(engine.inputs)
    first, second = plan_for(engine), plan_for(engine)
    assert first["plan_fingerprint"] == second["plan_fingerprint"]
    assert first["candidates"][0]["state"] == "new_gsis_candidate"
    assert engine.inputs == before and not engine.audits
    assert all(
        str(sql).lstrip().startswith(("SELECT", "SET TRANSACTION READ ONLY"))
        for sql, _ in engine.calls
    )
    assert not any("advisory" in str(sql) for sql, _ in engine.calls)
    assert engine.options[0] == dict(isolation_level="REPEATABLE READ") and engine.closed


@pytest.mark.parametrize(
    "field,value",
    [
        ("dataset_name", "other"),
        ("source_id", 2),
        ("status", "failed"),
        ("status", "partial"),
        ("status", "running"),
        ("finished_at", None),
        ("parameters", {"seasons": [2025]}),
        ("records_extracted", 2),
        ("parameters", {"seasons": [True]}),
        ("source_code", "other"),
    ],
)
def test_ineligible_runs(engine, field, value):
    engine.inputs["runs"][0][field] = value
    with pytest.raises(ValueError):
        plan_for(engine) if field != "parameters" else source.load_inputs(
            engine, 1, [dict(season=2024, ingestion_run_id=53)]
        )


def test_missing_run(engine):
    engine.inputs["runs"] = []
    with pytest.raises(ValueError):
        source.load_inputs(engine, 1, [dict(season=2024, ingestion_run_id=53)])


@pytest.mark.parametrize(
    "field,value",
    [
        ("source_id", 9),
        ("source_partition_season", 2025),
        ("season", 2025),
        ("source_record_hash", "a" * 64),
    ],
)
def test_invalid_membership_or_raw_integrity(engine, field, value):
    engine.inputs["rows"][0][field] = value
    with pytest.raises(ValueError):
        plan_for(engine)


def test_duplicate_grain(engine):
    engine.inputs["rows"].append(copy.deepcopy(engine.inputs["rows"][0]))
    engine.inputs["runs"][0]["records_extracted"] = 2
    with pytest.raises(ValueError, match="Duplicate"):
        plan_for(engine)


def test_already_mapped_and_conflicting_espn(engine):
    engine.inputs["players"] = [7, 8]
    engine.inputs["mappings"] = [dict(namespace="gsis", external_id=A, player_id=7)]
    assert plan_for(engine)["candidates"][0]["player_id"] == 7
    engine.inputs["crosswalk"] = [crosswalk()]
    engine.inputs["mappings"].append(dict(namespace="espn", external_id="123", player_id=8))
    assert plan_for(engine)["candidates"][0]["state"] == "identity_conflict"


def test_trusted_crosswalk_attach_without_name_match(engine):
    engine.inputs["crosswalk"] = [crosswalk()]
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [dict(namespace="espn", external_id="123", player_id=7)]
    candidate = plan_for(engine)["candidates"][0]
    assert candidate["state"] == "link_existing_verified" and candidate["player_id"] == 7


@pytest.mark.parametrize("mapped", [False, True])
def test_shared_espn_blocks_both_gsis(engine, mapped):
    engine.inputs = data([raw(A, 1), raw(B, 2)])
    engine.inputs["crosswalk"] = [crosswalk(A), crosswalk(B, index=2)]
    if mapped:
        engine.inputs["players"] = [7]
        engine.inputs["mappings"] = [dict(namespace="espn", external_id="123", player_id=7)]
    result = plan_for(engine)
    for candidate in result["candidates"]:
        assert candidate["proposed_action"] == "BLOCK"
        assert candidate["crosswalk_conflicts"] == [
            dict(code="ESPN_HAS_MULTIPLE_GSIS", espn_id="123", gsis_ids=[A, B])
        ]


@pytest.mark.parametrize("mapped", [False, True])
def test_multiple_espn_blocks_even_with_only_one_mapped(engine, mapped):
    engine.inputs["crosswalk"] = [crosswalk(), crosswalk(espn="456", index=2)]
    if mapped:
        engine.inputs["players"] = [7]
        engine.inputs["mappings"] = [dict(namespace="espn", external_id="123", player_id=7)]
    candidate = plan_for(engine)["candidates"][0]
    assert candidate["proposed_action"] == "BLOCK"
    assert candidate["crosswalk_conflicts"] == [
        dict(code="GSIS_HAS_MULTIPLE_ESPN", gsis_id=A, espn_ids=["123", "456"])
    ]


def test_attach_target_with_other_gsis_is_blocked(engine):
    engine.inputs["crosswalk"] = [crosswalk()]
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [
        dict(namespace="espn", external_id="123", player_id=7),
        dict(namespace="gsis", external_id=B, player_id=7),
    ]
    candidate = plan_for(engine)["candidates"][0]
    assert candidate["proposed_action"] == "BLOCK"
    assert candidate["crosswalk_conflicts"] == [
        dict(code="CANONICAL_TARGET_HAS_OTHER_GSIS", player_id=7, gsis_ids=[B])
    ]


def test_reverse_crosswalk_outside_snapshot_is_pinned(engine):
    from nfl_quant.ingestion.nflverse.depth_chart_contract import SNAPSHOT_FIELDS, adapt_depth_chart

    from .conftest import NOW

    payload = dict.fromkeys(SNAPSHOT_FIELDS, None)
    payload.update(team="A", gsis_id=B, espn_id="123", dt=NOW.isoformat())
    reverse = dict(
        adapt_depth_chart(payload, source_partition_season=2025, observed_at=NOW),
        raw_depth_chart_id=8,
        ingestion_run_id=15,
        era="snapshot",
        source_id=1,
        run_parameters={"seasons": [2025]},
        run_finished_at=NOW,
    )
    engine.inputs["crosswalk"] = [crosswalk(), reverse]
    result = plan_for(engine)
    assert [c["gsis_id"] for c in result["candidates"]] == [A]
    candidate = result["candidates"][0]
    assert candidate["proposed_action"] == "BLOCK"
    assert {r["gsis_id"] for r in candidate["reverse_crosswalk"]} == {A, B}
    assert len(result["snapshot"]["crosswalk"]) == 2
    engine.inputs["crosswalk"].reverse()
    assert plan_for(engine)["plan_fingerprint"] == result["plan_fingerprint"]


@pytest.mark.parametrize("mapped", [False, True])
def test_consistent_repeated_crosswalk_is_valid(engine, mapped):
    engine.inputs["crosswalk"] = [crosswalk(), crosswalk(index=2)]
    if mapped:
        engine.inputs["players"] = [7]
        engine.inputs["mappings"] = [dict(namespace="espn", external_id="123", player_id=7)]
    candidate = plan_for(engine)["candidates"][0]
    assert candidate["proposed_action"] == ("ATTACH_EXISTING" if mapped else "CREATE_GSIS_ONLY")
    assert not candidate["crosswalk_conflicts"]
    assert len(candidate["crosswalk"]) == 2


def test_modern_crosswalk_and_scope_counts(engine):
    from nfl_quant.ingestion.nflverse.depth_chart_contract import SNAPSHOT_FIELDS, adapt_depth_chart

    from .conftest import NOW

    payload = dict.fromkeys(SNAPSHOT_FIELDS, None)
    payload.update(team="A", gsis_id=A, espn_id="123", dt=NOW.isoformat())
    modern = dict(
        adapt_depth_chart(payload, source_partition_season=2025, observed_at=NOW),
        raw_depth_chart_id=8,
        ingestion_run_id=15,
        era="snapshot",
        source_id=1,
        run_parameters={"seasons": [2025]},
        run_finished_at=NOW,
    )
    engine.inputs["crosswalk"] = [modern]
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [dict(namespace="espn", external_id="123", player_id=7)]
    result = plan_for(engine)
    assert result["candidates"][0]["proposed_action"] == "ATTACH_EXISTING"
    assert result["scope_counts"][0]["source_rows"] == 1


def test_source_settings_are_not_exported(engine):
    engine.inputs["runs"][0]["parameters"]["connection_string"] = "SECRET"
    assert "SECRET" not in str(plan_for(engine))


def test_relevant_alias_change_alters_plan(engine):
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [dict(namespace="gsis", external_id=A, player_id=7)]
    before = plan_for(engine)
    engine.inputs["mappings"].append(dict(namespace="espn", external_id="123", player_id=7))
    assert plan_for(engine)["plan_fingerprint"] != before["plan_fingerprint"]


def test_name_only_does_not_link(engine):
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [dict(namespace="espn", external_id="123", player_id=7)]
    assert plan_for(engine)["candidates"][0]["proposed_action"] == "CREATE_GSIS_ONLY"


def test_malformed_crosswalk_blocks(engine):
    engine.inputs["crosswalk"] = [crosswalk(espn="bad")]
    assert plan_for(engine)["candidates"][0]["state"] == "insufficient_evidence"


def test_anonymous_invalid_and_multiple_seasons():
    engine = Engine(
        data([raw(A, 1), raw(A, 2), raw(A, 3, 2025, 54), raw(None, 4), raw(" 00-0000001", 5)])
    )
    result = plan_for(engine)
    assert (
        result["counts"]["anonymous_rows"] == 1 and result["anonymous"][0]["state"] == "anonymous"
    )
    assert len(result["candidates"]) == 2
    assert next(c for c in result["candidates"] if c["gsis_id"] == A)["affected_rows"] == 3
    assert any(c["state"] == "invalid_gsis" for c in result["candidates"])


def test_historical_eight_are_fixture_only():
    fixtures = [
        ("00-0037319", 2),
        ("00-0038666", 1),
        ("00-0039617", 1),
        ("00-0039640", 1),
        ("00-0041320", 2),
        ("00-0041363", 4),
        ("00-0041400", 3),
        ("00-0041439", 3),
    ]
    rows = []
    for gid, count in fixtures:
        for _ in range(count):
            rows.append(raw(gid, len(rows) + 1))
    rows += [raw(None, len(rows) + i + 1) for i in range(51)]
    engine = Engine(data(rows))
    result = plan_for(engine)
    assert len(result["candidates"]) == 8 and result["counts"]["unmapped_rows"] == 17
    assert result["counts"]["anonymous_rows"] == 51
    assert all(c["decision"] == "pending" for c in result["candidates"])
    # Legitimate offensive production changes source provenance, never identity classification.
    from nfl_quant.ingestion.nflverse.player_stats_contract import adapt_player_stats

    row = next(r for r in engine.inputs["rows"] if r["source_player_id"] == "00-0039617")
    payload = dict(
        row["raw_payload"], targets=3, receptions=1, receiving_yards=15, carries=5, rushing_yards=24
    )
    row.update(
        adapt_player_stats(payload, source_partition_season=2024, observed_at=row["observed_at"])
    )
    updated = plan_for(engine)
    assert [(c["gsis_id"], c["state"]) for c in result["candidates"]] == [
        (c["gsis_id"], c["state"]) for c in updated["candidates"]
    ]


@pytest.mark.parametrize("change", ["game", "team", "period"])
def test_game_team_integrity_diagnostics(engine, change):
    if change == "game":
        engine.inputs["games"] = []
    elif change == "team":
        engine.inputs["teams"][0]["team_id"] = 9
    else:
        engine.inputs["games"][0]["season"] = 2025
    assert plan_for(engine)["diagnostics"]


def test_fingerprint_ignores_creation_time_and_order(engine):
    engine.inputs = data([raw(A, 1), raw(B, 2)])
    first = plan_for(engine)
    engine.inputs["rows"].reverse()
    second = plan_for(engine)
    second["created_at"] = "2099-01-01T00:00:00+00:00"
    assert first["plan_fingerprint"] == plan.fingerprint(second)
    assert len(plan_for(engine, [A])["candidates"]) == 1
