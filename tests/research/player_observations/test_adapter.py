"""Synthetic pinned research exports; no data loading, DB or operational workflows."""

from copy import deepcopy
from datetime import UTC, date, datetime, timedelta, timezone
from random import Random
from types import MappingProxyType

import numpy as np
import pytest

from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.ingestion.nflverse.player_stats_contract import adapt_player_stats
from nfl_quant.research.player_observations.adapter import adapt_pinned_player_observations
from nfl_quant.research.player_observations.definitions import (
    ACCEPTED_FIELDS,
    EVALUATION_CLASS,
    EXCLUDED_FIELDS,
    EXCLUSION_REASONS,
    GAME_FIELDS,
    MAPPING_FIELDS,
    MEMBERSHIP_FIELDS,
    PROVENANCE_FIELDS,
    RAW_FIELDS,
    REPORT_FIELDS,
    SNAPSHOT_FIELDS,
    STAT_FIELDS,
    VERSION,
)

FIRST = datetime(2026, 10, 1, tzinfo=UTC)
OBSERVED = FIRST + timedelta(days=1)


def raw_row(
    identity=1,
    *,
    source_id=1,
    season=2024,
    source_game="g1",
    player="00-0000001",
    team="A",
    season_type="REG",
    extra=None,
    **stats,
):
    payload = dict(
        player_id=player,
        season=season,
        season_type=season_type,
        week=1,
        game_id=source_game,
        team=team,
        **dict.fromkeys(STAT_FIELDS, 0),
    )
    payload.update(stats)
    payload.update(extra or {})
    row = adapt_player_stats(payload, source_partition_season=season, observed_at=FIRST)
    return dict(
        row, raw_player_stats_id=identity, source_id=source_id, ingestion_run_id=9 + source_id
    )


def add(
    data,
    *,
    identity=2,
    source_id=1,
    season=2024,
    source_game="g2",
    player="00-0000001",
    team="A",
    game_id=101,
    player_id=8,
    team_id=2,
    phase="regular",
    **stats,
):
    row = raw_row(
        identity,
        source_id=source_id,
        season=season,
        source_game=source_game,
        player=player,
        team=team,
        **stats,
    )
    data["raw_rows"].append(row)
    scope = next(
        (
            s
            for s in data["snapshots"]
            if (s["source_id"], s["source_partition_season"]) == (source_id, season)
        ),
        None,
    )
    if scope is None:
        scope = dict(
            source_id=source_id,
            source_partition_season=season,
            ingestion_run_id=50 + len(data["snapshots"]),
            dataset_name="player_stats_weekly",
            status="succeeded",
            source_row_count=0,
        )
        data["snapshots"].append(scope)
    scope["source_row_count"] += 1
    data["memberships"].append(
        dict(
            source_id=source_id,
            source_partition_season=season,
            ingestion_run_id=scope["ingestion_run_id"],
            raw_player_stats_id=identity,
            observed_at=OBSERVED,
        )
    )
    if not any(
        m["source_id"] == source_id and m["external_id"] == source_game
        for m in data["game_mappings"]
    ):
        data["game_mappings"].append(
            dict(
                source_id=source_id,
                external_id=source_game,
                game_id=game_id,
                verified=True,
                evidence_id=f"game-{game_id}",
            )
        )
    if player is not None and not any(m["external_id"] == player for m in data["player_mappings"]):
        data["player_mappings"].append(
            dict(
                namespace="gsis",
                external_id=player,
                player_id=player_id,
                verified=True,
                unaffected=True,
                evidence_id=f"player-{player}",
            )
        )
    if not any(
        m["source_id"] == source_id and m["external_id"] == team for m in data["team_mappings"]
    ):
        data["team_mappings"].append(
            dict(
                source_id=source_id,
                external_id=team,
                team_id=team_id,
                valid_from=None,
                valid_to=None,
                verified=True,
                evidence_id=f"team-{team}",
            )
        )
    if not any(g["game_id"] == game_id for g in data["games"]):
        data["games"].append(
            dict(
                game_id=game_id,
                season=season,
                season_phase=phase,
                week=1,
                kickoff_at=datetime(season, 9, 8, 20, tzinfo=UTC) + timedelta(days=identity - 1),
                home_team_id=team_id,
                away_team_id=3 if team_id != 3 else 4,
            )
        )


@pytest.fixture
def inputs():
    data = dict(
        snapshots=[],
        memberships=[],
        raw_rows=[],
        game_mappings=[],
        player_mappings=[],
        team_mappings=[],
        games=[],
        mapping_provenance=dict(
            mapping_snapshot_id="synthetic-map-1",
            resolver_version="reviewed-v1",
            evidence_sha256="a" * 64,
        ),
    )
    add(data, identity=1, source_game="g1", game_id=100)
    return data


def accepted(data):
    return adapt_pinned_player_observations(**data)["accepted_observations"]


def reason(data):
    report = adapt_pinned_player_observations(**data)
    assert (
        report["counts"]["input_observations"]
        == report["counts"]["accepted_observations"] + report["counts"]["excluded_observations"]
    )
    return report["excluded_observations"][0]["exclusion_reason"]


def test_valid_snapshot_complete_schema_and_retrospective_lineage(inputs):
    report = adapt_pinned_player_observations(**inputs)
    assert tuple(report) == REPORT_FIELDS
    assert tuple(report["accepted_observations"][0]) == ACCEPTED_FIELDS
    row = report["accepted_observations"][0]
    assert (row["game_id"], row["player_id"], row["team_id"]) == (100, 8, 2)
    assert row["selected_ingestion_run_id"] == 50
    assert row["raw_ingestion_run_id"] == 10
    assert row["source_first_observed_at"] == FIRST
    assert row["source_observed_at"] == OBSERVED
    assert row["hash_validation"] == "payload_verified"
    assert all(row[field] == 0 for field in STAT_FIELDS)
    assert row["evaluation_class"] == report["evaluation_class"] == EVALUATION_CLASS
    assert row["research_contract_version"] == report["research_contract_version"] == VERSION
    assert report["snapshot_reconciled"] is True
    assert report["upstream_coverage"] == "NOT_CERTIFIED"
    assert report["identity_verification"] == "CALLER_ASSERTED"
    assert report["counts"]["accepted_observations"] == report["counts"]["input_observations"] == 1
    assert report["counts"]["membership_rows"] == 1
    assert report["excluded_observations"] == []
    assert row["game_mapping_evidence_ids"] == ["game-100"]
    assert all(
        field not in row for field in ("completed_at", "available_at", "information_cutoff_at")
    )
    assert report["research_fingerprint"] == build_source_record_hash(
        {k: v for k, v in report.items() if k != "research_fingerprint"}
    )


def test_all_seven_values_signed_zero_and_lateral_semantics(inputs):
    inputs["raw_rows"] = [
        raw_row(
            targets=0,
            receptions=0,
            receiving_yards=-4,
            receiving_tds=1,
            carries=2,
            rushing_yards=12,
            rushing_tds=3,
        )
    ]
    row = accepted(inputs)[0]
    assert [row[f] for f in STAT_FIELDS] == [0, 0, -4, 1, 2, 12, 3]
    assert row["source_player_id"] == "00-0000001"
    inputs["raw_rows"] = [raw_row(targets=1, receptions=2)]
    assert accepted(inputs)[0]["receptions"] == 2


def test_multiple_partitions_sources_and_same_season_team_changes(inputs):
    add(inputs, identity=2, source_game="g2", game_id=101, team="B", team_id=4, receiving_yards=9)
    add(inputs, identity=3, source_game="g3", game_id=102, season=2025)
    add(
        inputs,
        identity=4,
        source_game="other-provider-game",
        game_id=103,
        source_id=2,
        player="00-0000002",
        player_id=9,
    )
    report = adapt_pinned_player_observations(**inputs)
    assert report["counts"]["selected_snapshots"] == 3
    assert report["counts"]["accepted_observations"] == 4
    assert [
        r["team_id"]
        for r in report["accepted_observations"]
        if r["player_id"] == 8 and r["season"] == 2024
    ] == [2, 4]
    assert sum(s["source_row_count"] for s in report["snapshots"]) == 4


@pytest.mark.parametrize("field", SNAPSHOT_FIELDS)
def test_missing_snapshot_fields_are_structural_errors(inputs, field):
    del inputs["snapshots"][0][field]
    with pytest.raises(ValueError, match=field):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize("field", MEMBERSHIP_FIELDS)
def test_missing_membership_fields_are_structural_errors(inputs, field):
    del inputs["memberships"][0][field]
    with pytest.raises(ValueError, match=field):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize("field", RAW_FIELDS)
def test_missing_raw_fields_are_not_row_exclusions(inputs, field):
    del inputs["raw_rows"][0][field]
    with pytest.raises(ValueError, match=field):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize("changes", [{}, {"ingestion_run_id": 51}])
def test_duplicate_or_conflicting_snapshot_selection_fails(inputs, changes):
    inputs["snapshots"].append(dict(inputs["snapshots"][0], **changes))
    with pytest.raises(ValueError, match="selected source partition"):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize(
    "case",
    [
        "duplicate_raw",
        "duplicate_membership",
        "missing_raw",
        "missing_membership",
        "count",
        "wrong_run",
        "wrong_partition",
        "unknown_partition",
        "wrong_source",
    ],
)
def test_snapshot_membership_and_raw_reconciliation_fail_closed(inputs, case):
    if case == "duplicate_raw":
        inputs["raw_rows"].append(deepcopy(inputs["raw_rows"][0]))
    elif case == "duplicate_membership":
        inputs["memberships"].append(deepcopy(inputs["memberships"][0]))
    elif case == "missing_raw":
        inputs["raw_rows"] = []
    elif case == "missing_membership":
        inputs["memberships"] = []
    elif case == "count":
        inputs["snapshots"][0]["source_row_count"] = 2
    elif case == "wrong_run":
        inputs["memberships"][0]["ingestion_run_id"] = 51
    elif case == "wrong_partition":
        inputs["memberships"][0]["source_partition_season"] = 2025
    elif case == "unknown_partition":
        inputs["snapshots"] = []
    else:
        inputs["memberships"][0]["source_id"] = 2
    with pytest.raises(ValueError):
        adapt_pinned_player_observations(**inputs)


def test_duplicate_version_selection_including_anonymous_rows_is_structural(inputs):
    inputs["raw_rows"].append(raw_row(2, targets=1))
    with pytest.raises(ValueError, match="version selection"):
        adapt_pinned_player_observations(**inputs)
    inputs["raw_rows"] = [raw_row(player=None), raw_row(2, player=None, receiving_yards=1)]
    with pytest.raises(ValueError, match="version selection"):
        adapt_pinned_player_observations(**inputs)


def test_duplicate_hash_reference_cannot_select_multiple_raw_ids(inputs):
    add(inputs, source_game="g2", game_id=101)
    for row in inputs["raw_rows"]:
        row.pop("raw_payload")
        row["source_record_hash"] = "f" * 64
    with pytest.raises(ValueError, match="semantic version"):
        adapt_pinned_player_observations(**inputs)


def test_selected_run_cannot_belong_to_two_sources(inputs):
    add(inputs, source_id=2, player="00-0000002", player_id=9)
    inputs["snapshots"][1]["ingestion_run_id"] = 50
    with pytest.raises(ValueError, match="source ownership"):
        adapt_pinned_player_observations(**inputs)


def test_original_raw_run_can_differ_and_reobserved_versions_preserve_clocks(inputs):
    inputs["raw_rows"][0]["ingested_at"] = FIRST - timedelta(minutes=1)
    row = accepted(inputs)[0]
    assert row["raw_ingestion_run_id"] != row["selected_ingestion_run_id"]
    assert row["raw_ingested_at"] == FIRST - timedelta(minutes=1)
    assert row["source_first_observed_at"] == FIRST
    assert row["source_observed_at"] == OBSERVED


def test_hash_reference_mode_does_not_claim_payload_verification(inputs):
    full = adapt_pinned_player_observations(**inputs)
    inputs["raw_rows"][0].pop("raw_payload")
    report = adapt_pinned_player_observations(**inputs)
    assert report["accepted_observations"][0]["hash_validation"] == "reference_only"
    assert report["counts"]["hash_validation_counts"]["reference_only"] == 1
    assert report["research_fingerprint"] != full["research_fingerprint"]
    # Without payload this is a changed projection with only a hash reference.
    inputs["raw_rows"][0]["receiving_yards"] = 1
    assert (
        adapt_pinned_player_observations(**inputs)["research_fingerprint"]
        != report["research_fingerprint"]
    )


@pytest.mark.parametrize("case", ["payload_stat", "projection_stat", "hash", "null_payload"])
def test_supplied_payload_integrity_mismatch_is_structural(inputs, case):
    if case == "payload_stat":
        inputs["raw_rows"][0]["raw_payload"]["targets"] = 2
    elif case == "projection_stat":
        inputs["raw_rows"][0]["targets"] = 2
    elif case == "hash":
        inputs["raw_rows"][0]["source_record_hash"] = "0" * 64
    else:
        inputs["raw_rows"][0]["raw_payload"] = None
    with pytest.raises(ValueError, match="payload|integrity"):
        adapt_pinned_player_observations(**inputs)


def test_existing_signed_zero_semantic_compatibility_is_reused_without_mutation(inputs):
    inputs["raw_rows"] = [raw_row(extra={"racr": -0.0})]
    inputs["raw_rows"][0]["raw_payload"]["racr"] = 0.0
    before = deepcopy(inputs)
    row = accepted(inputs)[0]
    assert row["hash_validation"] == "signed_zero_compatible"
    assert row["source_record_hash"] == before["raw_rows"][0]["source_record_hash"]
    assert inputs == before


@pytest.mark.parametrize("field", STAT_FIELDS)
@pytest.mark.parametrize("bad", [None, True, np.bool_(False), 1.0, "1", 2**31])
def test_statistical_values_reuse_the_strict_source_contract(inputs, field, bad):
    inputs["raw_rows"][0][field] = bad
    with pytest.raises(ValueError, match=field):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize(
    "field", ["targets", "receptions", "carries", "receiving_tds", "rushing_tds"]
)
def test_negative_count_rejected_even_for_anonymous_observations(inputs, field):
    inputs["raw_rows"] = [raw_row(player=None)]
    inputs["raw_rows"][0][field] = -1
    with pytest.raises(ValueError, match=field):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize("field", ["receiving_yards", "rushing_yards"])
def test_signed_yardage_underflow_rejected(inputs, field):
    inputs["raw_rows"][0][field] = -(2**31) - 1
    with pytest.raises(ValueError, match=field):
        adapt_pinned_player_observations(**inputs)


def test_anonymous_and_missing_mappings_are_excluded_not_invented(inputs):
    inputs["raw_rows"] = [raw_row(player=None)]
    assert reason(inputs) == "ANONYMOUS_PLAYER"
    inputs["raw_rows"] = [raw_row()]
    inputs["player_mappings"] = []
    assert reason(inputs) == "MISSING_PLAYER_MAPPING"
    inputs["player_mappings"] = [
        dict(
            namespace="gsis",
            external_id="00-0000001",
            player_id=8,
            verified=True,
            unaffected=True,
            evidence_id="p",
        )
    ]
    inputs["game_mappings"] = []
    assert reason(inputs) == "MISSING_GAME_MAPPING"


@pytest.mark.parametrize("kind", ["game", "player", "team"])
def test_unverified_mapping_existence_is_not_acceptance(inputs, kind):
    inputs[f"{kind}_mappings"][0]["verified"] = False
    assert reason(inputs) == f"UNVERIFIED_{kind.upper()}_MAPPING"


def test_mixed_verification_assertions_do_not_choose_the_convenient_one(inputs):
    inputs["player_mappings"].append(
        dict(inputs["player_mappings"][0], verified=False, evidence_id="unreviewed")
    )
    assert reason(inputs) == "UNVERIFIED_PLAYER_MAPPING"


def test_transitive_player_conflicts_quarantine_all_affected_observations(inputs):
    add(inputs, identity=2, player="00-0000002", player_id=9)
    add(inputs, identity=3, source_game="g3", game_id=102, player="00-0000003", player_id=10)
    add(inputs, identity=4, source_game="g4", game_id=103, player="00-0000004", player_id=20)
    inputs["player_mappings"].append(
        dict(inputs["player_mappings"][0], player_id=9, evidence_id="conflict-1")
    )
    inputs["player_mappings"].append(
        dict(inputs["player_mappings"][1], player_id=10, verified=False, evidence_id="conflict-2")
    )
    result = adapt_pinned_player_observations(**inputs)
    assert [r["player_id"] for r in result["accepted_observations"]] == [20]
    assert len(result["excluded_observations"]) == 3
    assert {r["exclusion_reason"] for r in result["excluded_observations"]} == {
        "CONFLICTING_PLAYER_IDENTITY"
    }


def test_espn_ownership_conflict_taints_a_supplied_gsis_owner(inputs):
    inputs["player_mappings"] += [
        dict(
            namespace="espn",
            external_id="espn-1",
            player_id=p,
            verified=True,
            unaffected=True,
            evidence_id=f"e-{p}",
        )
        for p in (8, 9)
    ]
    assert reason(inputs) == "CONFLICTING_PLAYER_IDENTITY"


def test_explicitly_affected_owner_quarantines_other_aliases(inputs):
    add(inputs, player="00-0000002", player_id=8)
    inputs["player_mappings"][0]["unaffected"] = False
    report = adapt_pinned_player_observations(**inputs)
    assert report["accepted_observations"] == []
    assert {r["exclusion_reason"] for r in report["excluded_observations"]} == {
        "AFFECTED_PLAYER_IDENTITY"
    }


def test_legitimate_multiple_identifiers_for_one_player_remain_valid_across_games(inputs):
    add(inputs, player="00-0000002", player_id=8)
    assert [r["player_id"] for r in accepted(inputs)] == [8, 8]


@pytest.mark.parametrize("kind", ["game", "team"])
def test_conflicts_taint_other_aliases_not_only_ambiguous_mapping_rows(inputs, kind):
    if kind == "game":
        add(inputs, source_game="g2", game_id=100, player="00-0000002", player_id=9)
        inputs["game_mappings"].append(
            dict(inputs["game_mappings"][0], game_id=101, evidence_id="conflict")
        )
    else:
        add(inputs, source_game="g2", team="B", team_id=3, player="00-0000002", player_id=9)
        inputs["team_mappings"].append(
            dict(inputs["team_mappings"][0], team_id=3, evidence_id="conflict")
        )
    report = adapt_pinned_player_observations(**inputs)
    assert report["accepted_observations"] == []
    assert len(report["excluded_observations"]) == 2
    assert all(
        r["exclusion_reason"] == f"CONFLICTING_{kind.upper()}_IDENTITY"
        for r in report["excluded_observations"]
    )


def test_canonical_collisions_fail_entire_call_even_when_a_row_would_be_ineligible(inputs):
    add(inputs, player="00-0000002", player_id=8, game_id=100)
    with pytest.raises(ValueError, match="Canonical player-game collision"):
        adapt_pinned_player_observations(**inputs)
    inputs["raw_rows"][1] = raw_row(2, source_game="g2", player="00-0000002", season_type="POST")
    with pytest.raises(ValueError, match="Canonical player-game collision"):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize(
    "case, expected",
    [
        ("metadata", "MISSING_GAME_METADATA"),
        ("team", "MISSING_TEAM_MAPPING"),
        ("range", "TEAM_MAPPING_OUT_OF_RANGE"),
        ("season", "SEASON_PHASE_MISMATCH"),
        ("phase", "SEASON_PHASE_MISMATCH"),
        ("week", "SEASON_PHASE_MISMATCH"),
        ("membership", "GAME_TEAM_MISMATCH"),
        ("unknown_phase", "UNSUPPORTED_SOURCE_PHASE"),
        ("postseason", "NONREGULAR_SEASON"),
        ("preseason", "NONREGULAR_SEASON"),
    ],
)
def test_game_attribution_and_cohort_exclusion_reasons(inputs, case, expected):
    if case == "metadata":
        inputs["games"] = []
    elif case == "team":
        inputs["team_mappings"] = []
    elif case == "range":
        inputs["team_mappings"][0]["valid_to"] = date(2023, 1, 1)
    elif case == "membership":
        inputs["team_mappings"][0]["team_id"] = 4
    elif case == "season":
        inputs["games"][0]["season"] = 2025
    elif case == "week":
        inputs["games"][0]["week"] = None
    elif case == "phase":
        inputs["raw_rows"] = [raw_row(season_type="POST")]
    elif case == "unknown_phase":
        inputs["raw_rows"] = [raw_row(season_type="UNREVIEWED")]
    else:
        phase = "POST" if case == "postseason" else "PRE"
        inputs["raw_rows"] = [raw_row(season_type=phase)]
        inputs["games"][0]["season_phase"] = case
    assert reason(inputs) == expected


def test_inclusive_utc_team_validity_and_no_participation_inference(inputs):
    day = inputs["games"][0]["kickoff_at"].date()
    inputs["team_mappings"][0].update(valid_from=day, valid_to=day)
    assert len(accepted(inputs)) == 1
    assert "participation" not in accepted(inputs)[0]


def test_exclusion_precedence_and_exact_accounting_including_zero_production(inputs):
    inputs["raw_rows"] = [raw_row(player=None, season_type="POST")]
    add(inputs, identity=2, player="00-0000002", player_id=9)
    inputs["player_mappings"] = [m for m in inputs["player_mappings"] if m["player_id"] != 9]
    add(inputs, identity=3, source_game="g3", game_id=102, player="00-0000003", player_id=10)
    report = adapt_pinned_player_observations(**inputs)
    assert [r["exclusion_reason"] for r in report["excluded_observations"]] == [
        "ANONYMOUS_PLAYER",
        "MISSING_PLAYER_MAPPING",
    ]
    assert tuple(report["excluded_observations"][0]) == EXCLUDED_FIELDS
    assert report["counts"]["input_observations"] == 3
    assert report["counts"]["accepted_observations"] == 1
    assert report["counts"]["excluded_observations"] == 2
    assert set(report["counts"]["exclusions_by_reason"]) == set(EXCLUSION_REASONS)
    assert sum(report["counts"]["exclusions_by_reason"].values()) == 2
    assert report["accepted_observations"][0]["receiving_yards"] == 0


@pytest.mark.parametrize("field", GAME_FIELDS)
def test_required_game_metadata_is_validated_even_if_unreferenced(inputs, field):
    del inputs["games"][0][field]
    with pytest.raises(ValueError, match=field):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize("bad", [None, True, datetime(2024, 9, 8), "2024-09-08"])
def test_kickoff_is_aware_not_inferred(inputs, bad):
    inputs["games"][0]["kickoff_at"] = bad
    with pytest.raises(ValueError, match="kickoff_at"):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize("field", PROVENANCE_FIELDS)
def test_mapping_provenance_is_required(inputs, field):
    del inputs["mapping_provenance"][field]
    with pytest.raises(ValueError, match=field):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize("kind", ["game", "player", "team"])
@pytest.mark.parametrize("bad", [1, "True", np.bool_(True), None])
def test_mapping_verification_requires_genuine_boolean(inputs, kind, bad):
    inputs[f"{kind}_mappings"][0]["verified"] = bad
    with pytest.raises(ValueError, match="verified"):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize("kind", ["game", "player", "team"])
def test_duplicate_mapping_assertions_are_structural(inputs, kind):
    inputs[f"{kind}_mappings"].append(deepcopy(inputs[f"{kind}_mappings"][0]))
    with pytest.raises(ValueError, match="Duplicate.*mapping"):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize("kind", MAPPING_FIELDS)
def test_malformed_identity_mapping_ids_are_not_exclusions(inputs, kind):
    inputs[f"{kind}_mappings"][0][f"{kind}_id"] = True
    with pytest.raises(ValueError, match=f"{kind}_id"):
        adapt_pinned_player_observations(**inputs)


def test_timestamp_source_metadata_and_validity_validation(inputs):
    inputs["memberships"][0]["observed_at"] = FIRST - timedelta(microseconds=1)
    with pytest.raises(ValueError, match="precedes first_observed_at"):
        adapt_pinned_player_observations(**inputs)
    inputs["memberships"][0]["observed_at"] = OBSERVED
    inputs["team_mappings"][0].update(valid_from=date(2025, 1, 1), valid_to=date(2024, 1, 1))
    with pytest.raises(ValueError, match="reversed"):
        adapt_pinned_player_observations(**inputs)


def test_utc_and_all_input_ordering_are_deterministic(inputs):
    add(inputs, source_game="g2", game_id=101, player="00-0000002", player_id=9)
    expected = adapt_pinned_player_observations(**inputs)
    random = Random(42)
    for _ in range(4):
        shuffled = deepcopy(inputs)
        for value in shuffled.values():
            if isinstance(value, list):
                random.shuffle(value)
        assert adapt_pinned_player_observations(**shuffled) == expected
    local = timezone(timedelta(hours=-5))
    for row in inputs["raw_rows"]:
        row["first_observed_at"] = row["first_observed_at"].astimezone(local)
    for row in inputs["memberships"]:
        row["observed_at"] = row["observed_at"].astimezone(local)
    for row in inputs["games"]:
        row["kickoff_at"] = row["kickoff_at"].astimezone(local)
    assert adapt_pinned_player_observations(**inputs) == expected


@pytest.mark.parametrize(
    "change",
    [
        "statistics",
        "auxiliary_payload",
        "mapping_provenance",
        "mapping_evidence",
        "source_clock",
        "snapshot",
    ],
)
def test_research_fingerprint_tracks_selected_data_and_mapping_provenance(inputs, change):
    expected = adapt_pinned_player_observations(**inputs)["research_fingerprint"]
    if change == "statistics":
        inputs["raw_rows"] = [raw_row(receiving_yards=1)]
    elif change == "auxiliary_payload":
        inputs["raw_rows"] = [raw_row(extra={"auxiliary_only": "changed"})]
    elif change == "mapping_provenance":
        inputs["mapping_provenance"]["mapping_snapshot_id"] = "different-reviewed-export"
    elif change == "mapping_evidence":
        inputs["player_mappings"][0]["evidence_id"] = "new-evidence-reference"
    elif change == "source_clock":
        inputs["memberships"][0]["observed_at"] += timedelta(seconds=1)
    else:
        inputs["snapshots"][0]["ingestion_run_id"] = 51
        inputs["memberships"][0]["ingestion_run_id"] = 51
    assert adapt_pinned_player_observations(**inputs)["research_fingerprint"] != expected


def test_inputs_unchanged_and_outputs_fresh_on_success_and_failure(inputs):
    inputs["raw_rows"][0]["notes"] = {"nested": ["synthetic"]}
    before = deepcopy(inputs)
    expected = adapt_pinned_player_observations(**inputs)
    proxies = {
        key: MappingProxyType(value)
        if isinstance(value, dict)
        else (MappingProxyType(row) for row in value)
        for key, value in inputs.items()
    }
    assert adapt_pinned_player_observations(**proxies) == expected
    assert inputs == before
    result = adapt_pinned_player_observations(**inputs)
    result["accepted_observations"][0]["player_mapping_evidence_ids"].append("changed")
    result["mapping_provenance"]["mapping_snapshot_id"] = "changed"
    assert adapt_pinned_player_observations(**inputs) == expected
    bad = deepcopy(inputs)
    bad["memberships"].append(deepcopy(bad["memberships"][0]))
    bad_before = deepcopy(bad)
    with pytest.raises(ValueError):
        adapt_pinned_player_observations(**bad)
    assert bad == bad_before
    assert inputs == before


@pytest.mark.parametrize(
    "key",
    [
        "snapshots",
        "memberships",
        "raw_rows",
        "game_mappings",
        "player_mappings",
        "team_mappings",
        "games",
    ],
)
@pytest.mark.parametrize("bad", [None, {}, "row"])
def test_invalid_batch_types(inputs, key, bad):
    inputs[key] = bad
    with pytest.raises(ValueError, match="iterables"):
        adapt_pinned_player_observations(**inputs)


def test_empty_input_has_no_invented_rows_or_counts(inputs):
    for key in inputs:
        if key != "mapping_provenance":
            inputs[key] = []
    report = adapt_pinned_player_observations(**inputs)
    assert report["accepted_observations"] == report["excluded_observations"] == []
    assert report["counts"]["input_observations"] == 0
    assert report["counts"]["selected_snapshots"] == 0


@pytest.mark.parametrize("kind", ["player", "game"])
def test_unverified_candidates_cannot_conceal_cross_observation_collisions(inputs, kind):
    add(inputs, player="00-0000002", player_id=8, game_id=100)
    inputs[f"{kind}_mappings"][-1]["verified"] = False
    with pytest.raises(ValueError, match="Canonical player-game collision"):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize(
    "kind, field", [(kind, field) for kind, fields in MAPPING_FIELDS.items() for field in fields]
)
def test_every_mapping_projection_is_required(inputs, kind, field):
    del inputs[f"{kind}_mappings"][0][field]
    with pytest.raises(ValueError, match=field):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize("field", ["raw_player_stats_id", "source_id", "ingestion_run_id"])
@pytest.mark.parametrize("bad", [None, True, 0, 1.0, "1"])
def test_raw_identity_types_are_strict(inputs, field, bad):
    inputs["raw_rows"][0][field] = bad
    with pytest.raises(ValueError, match=field):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize(
    "changes", [{"status": "running"}, {"dataset_name": "other"}, {"source_row_count": True}]
)
def test_manifest_status_dataset_and_partition_counts_are_explicit(inputs, changes):
    inputs["snapshots"][0].update(changes)
    with pytest.raises(ValueError):
        adapt_pinned_player_observations(**inputs)


@pytest.mark.parametrize("original_run", [10, 50])
def test_original_run_ownership_is_consistent_across_raw_and_selected_sources(inputs, original_run):
    add(inputs, source_id=2, player="00-0000002", player_id=9)
    inputs["raw_rows"][1]["ingestion_run_id"] = original_run
    with pytest.raises(ValueError, match="source ownership"):
        adapt_pinned_player_observations(**inputs)
