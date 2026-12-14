"""DR-09 synthetic research contracts and independent rolling arithmetic."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone
from random import Random
from types import MappingProxyType

import numpy as np
import pytest

from nfl_quant.features.player_pregame_rolling.calculator import calculate_player_pregame_rolling
from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.ingestion.nflverse.player_stats_contract import adapt_player_stats
from nfl_quant.research.player_observations import definitions as parent
from nfl_quant.research.player_observations.adapter import adapt_pinned_player_observations
from nfl_quant.research.receiving_yards_dataset.builder import (
    build_retrospective_receiving_yards_dataset,
)
from nfl_quant.research.receiving_yards_dataset.definitions import (
    ANALYTICAL_FIELDS,
    AVERAGE_METRICS,
    COUNT_FIELDS,
    COVERAGE_FIELDS,
    EVALUATION_CLASS,
    HISTORY_COVERAGE_FIELDS,
    LABEL_FIELD,
    MATURITY_EXCLUDED_FIELDS,
    MATURITY_FIELDS,
    MODEL_INPUT_FIELDS,
    OBSERVATION_REFERENCE_FIELDS,
    REPORT_FIELDS,
    ROW_FIELDS,
    VERSION,
    WINDOW_SIZES,
)

BASE = datetime(2024, 9, 1, 20, tzinfo=UTC)
OBSERVED = datetime(2026, 12, 1, tzinfo=UTC)
SPLITS = dict(training_end_at=BASE + timedelta(days=3), validation_end_at=BASE + timedelta(days=5))


def event(game_id=1, **changes):
    return (
        dict(
            game_id=game_id,
            player_id=8,
            team_id=2,
            season=2024,
            kickoff_at=BASE + timedelta(days=game_id),
            **dict.fromkeys(parent.STAT_FIELDS, 0),
        )
        | changes
    )


def report_for(events):
    """Build genuine DR-08 reports from synthetic, explicit source projections."""
    bundle = dict(
        snapshots=[],
        memberships=[],
        raw_rows=[],
        game_mappings=[],
        player_mappings=[],
        team_mappings=[],
        games=[],
        mapping_provenance=dict(
            mapping_snapshot_id="synthetic-mappings",
            resolver_version="v1",
            evidence_sha256="a" * 64,
        ),
    )
    scopes, gm, pm, tm, games = {}, {}, {}, {}, {}
    identities = {
        (row["game_id"], row["player_id"]): index
        for index, row in enumerate(
            sorted(events, key=lambda row: (row["game_id"], str(row["player_id"]))), 1
        )
    }
    for row in events:
        index = identities[row["game_id"], row["player_id"]]
        season, game, player, team = (row[k] for k in ("season", "game_id", "player_id", "team_id"))
        source_player = str(player) if player is not None else None
        payload = dict(
            player_id=source_player,
            game_id=f"g{game}",
            team=f"t{team}",
            season=season,
            week=1,
            season_type="REG",
            **{k: row[k] for k in parent.STAT_FIELDS},
        )
        raw = adapt_player_stats(payload, source_partition_season=season, observed_at=OBSERVED)
        bundle["raw_rows"].append(
            dict(raw, raw_player_stats_id=index, source_id=1, ingestion_run_id=10)
        )
        bundle["memberships"].append(
            dict(
                source_id=1,
                source_partition_season=season,
                ingestion_run_id=50,
                raw_player_stats_id=index,
                observed_at=OBSERVED + timedelta(hours=1),
            )
        )
        if season not in scopes:
            scopes[season] = dict(
                source_id=1,
                source_partition_season=season,
                ingestion_run_id=50,
                dataset_name="player_stats_weekly",
                status="succeeded",
                source_row_count=0,
            )
        scopes[season]["source_row_count"] += 1
        gm[game] = dict(
            source_id=1,
            external_id=f"g{game}",
            game_id=game,
            verified=True,
            evidence_id=f"g-{game}",
        )
        if player is not None:
            pm[player] = dict(
                namespace="gsis",
                external_id=source_player,
                player_id=player,
                verified=True,
                unaffected=True,
                evidence_id=f"p-{player}",
            )
        tm[team] = dict(
            source_id=1,
            external_id=f"t{team}",
            team_id=team,
            valid_from=None,
            valid_to=None,
            verified=True,
            evidence_id=f"t-{team}",
        )
        teams = sorted({r["team_id"] for r in events if r["game_id"] == game})
        games[game] = dict(
            game_id=game,
            season=season,
            season_phase="regular",
            week=1,
            kickoff_at=row["kickoff_at"],
            home_team_id=teams[0],
            away_team_id=teams[1] if len(teams) > 1 else 99,
        )
    for name, values in (
        ("snapshots", scopes),
        ("game_mappings", gm),
        ("player_mappings", pm),
        ("team_mappings", tm),
        ("games", games),
    ):
        bundle[name] = list(values.values())
    return adapt_pinned_player_observations(**bundle)


def maturity(report):
    return [
        dict(
            game_id=game,
            parent_research_fingerprint=report["research_fingerprint"],
            is_final=True,
            statistics_final=True,
            evidence_reference=f"final-selected-game-{game}",
        )
        for game in sorted({r["game_id"] for r in report["accepted_observations"]})
    ]


def build(report, evidence=None, splits=None):
    return build_retrospective_receiving_yards_dataset(
        research_report=report,
        maturity_evidence=maturity(report) if evidence is None else evidence,
        split_configuration=SPLITS if splits is None else splits,
    )


def resign(report):
    report["research_fingerprint"] = build_source_record_hash(
        {k: v for k, v in report.items() if k != "research_fingerprint"}
    )
    return report


@pytest.fixture
def report():
    return report_for(
        [
            event(1),
            event(2, receiving_yards=-4),
            event(3, targets=2, receptions=1, receiving_yards=10),
            event(4),
        ]
    )


def test_exact_schemas_classification_lineage_and_separation(report):
    result = build(report)
    assert tuple(result) == REPORT_FIELDS
    assert tuple(result["counts"]) == COUNT_FIELDS
    assert tuple(result["history_coverage"]) == HISTORY_COVERAGE_FIELDS
    assert tuple(result["rows"][0]) == ROW_FIELDS
    assert tuple(result["rows"][1]["history_lineage"]["l3"][0]) == OBSERVATION_REFERENCE_FIELDS
    assert len(MODEL_INPUT_FIELDS) == 51 == len(set(MODEL_INPUT_FIELDS))
    assert len(ANALYTICAL_FIELDS) == 48
    assert len(COVERAGE_FIELDS) == 3
    assert len(ROW_FIELDS) == len(set(ROW_FIELDS)) == 83
    assert result["model_input_fields"] == list(MODEL_INPUT_FIELDS)
    assert result["label_field"] == LABEL_FIELD
    assert result["dataset_version"] == VERSION
    assert result["evaluation_class"] == EVALUATION_CLASS == "RETROSPECTIVE_RESEARCH"
    assert result["parent_research_fingerprint"] == report["research_fingerprint"]
    assert result["maturity_verification"] == "CALLER_ASSERTED"
    assert result["upstream_coverage"] == "NOT_CERTIFIED"
    assert result["identity_verification"] == "CALLER_ASSERTED"
    for row in result["rows"]:
        assert row["dataset_version"] == VERSION and row["evaluation_class"] == EVALUATION_CLASS
        assert row["source_observed_at"] > row["target_kickoff_at"]
        assert all(
            k not in row
            for k in ("completed_at", "available_at", "information_cutoff_at", *parent.STAT_FIELDS)
        )
        assert set(MODEL_INPUT_FIELDS).isdisjoint(
            (*parent.LINEAGE_FIELDS, LABEL_FIELD, "game_id", "player_id", "team_id")
        )


def test_all_sixteen_hand_calculated_metrics_across_three_windows():
    report = report_for(
        [
            event(
                1,
                targets=2,
                receptions=1,
                receiving_yards=10,
                receiving_tds=1,
                carries=1,
                rushing_yards=5,
            ),
            event(
                2,
                targets=4,
                receptions=3,
                receiving_yards=30,
                carries=2,
                rushing_yards=6,
                rushing_tds=1,
            ),
            event(3, receiving_yards=7, receiving_tds=1, carries=1, rushing_yards=-2),
            event(4),
        ]
    )
    row = build(report)["rows"][-1]
    expected = dict(
        avg_targets=2,
        avg_receptions=4 / 3,
        avg_carries=4 / 3,
        avg_opportunities=10 / 3,
        avg_touches=8 / 3,
        avg_receiving_yards=47 / 3,
        avg_rushing_yards=3,
        avg_scrimmage_yards=56 / 3,
        avg_receiving_tds=2 / 3,
        avg_rushing_tds=1 / 3,
        avg_scrimmage_touchdowns=1,
        catch_rate=2 / 3,
        yards_per_target=47 / 6,
        yards_per_reception=47 / 4,
        yards_per_carry=9 / 4,
        yards_per_touch=7,
    )
    for window in WINDOW_SIZES:
        assert row[f"{window}_games"] == 3
        for name, value in expected.items():
            assert row[f"{window}_{name}"] == pytest.approx(value)
    assert row["l3_catch_rate"] != pytest.approx((0.5 + 0.75) / 2)


@pytest.mark.parametrize("count", [0, 1, 2, 3, 4, 5, 7])
def test_empty_partial_and_latest_window_populations(count):
    events = [
        event(i, targets=i, receptions=i, receiving_yards=10 * i) for i in range(1, count + 1)
    ] + [event(20)]
    row = build(report_for(events))["rows"][-1]
    for window, limit in WINDOW_SIZES.items():
        n = count if limit is None else min(count, limit)
        assert row[f"{window}_games"] == n
        assert [r["game_id"] for r in row["history_lineage"][window]] == list(
            range(count - n + 1, count + 1)
        )
        if n:
            assert row[f"{window}_avg_targets"] == count - (n - 1) / 2
            assert row[f"{window}_yards_per_target"] == 10
        else:
            assert all(
                row[f"{window}_{metric}"] is None
                for metric in (
                    *[f"avg_{k}" for k in AVERAGE_METRICS],
                    "catch_rate",
                    "yards_per_target",
                    "yards_per_reception",
                    "yards_per_carry",
                    "yards_per_touch",
                )
            )


def test_zero_signed_lateral_ratios_above_one_and_large_integers():
    rows = build(
        report_for(
            [event(1, targets=0, receptions=0, receiving_yards=-4, receiving_tds=1), event(2)]
        )
    )["rows"]
    assert rows[-1]["l3_avg_receiving_yards"] == -4
    assert rows[-1]["l3_avg_receiving_tds"] == 1
    assert rows[-1]["l3_yards_per_reception"] is None
    row = build(
        report_for(
            [
                event(1, targets=1, receptions=2, receiving_yards=-4, carries=1, rushing_yards=-3),
                event(2),
            ]
        )
    )["rows"][-1]
    assert row["l3_catch_rate"] == 2 and row["l3_yards_per_target"] == -4
    assert row["l3_yards_per_touch"] == pytest.approx(-7 / 3)
    row = build(
        report_for(
            [event(1, targets=2**31 - 1, carries=2**31 - 1, receiving_yards=-(2**31)), event(2)]
        )
    )["rows"][-1]
    assert row["l3_avg_opportunities"] == 2 * (2**31 - 1)
    assert row["l3_avg_receiving_yards"] == -(2**31)


def test_observed_zero_production_counts_and_undefined_ratios():
    row = build(report_for([event(1), event(2)]))["rows"][-1]
    for window in WINDOW_SIZES:
        assert row[f"{window}_games"] == 1
        assert all(row[f"{window}_avg_{metric}"] == 0.0 for metric in AVERAGE_METRICS)
        assert row[f"{window}_catch_rate"] is None


def test_retrospective_selection_ties_future_target_season_team_and_player():
    events = [
        event(1, season=2023),
        event(2, receiving_yards=2),
        event(3, receiving_yards=3, team_id=4),
        event(4, kickoff_at=BASE + timedelta(days=3), receiving_yards=4),
        event(5, receiving_yards=500),
        event(6, receiving_yards=600),
        event(7, player_id=9, receiving_yards=700),
    ]
    rows = {r["game_id"]: r for r in build(report_for(events))["rows"]}
    assert [r["game_id"] for r in rows[3]["history_lineage"]["season"]] == [2]
    assert [r["game_id"] for r in rows[4]["history_lineage"]["season"]] == [2]
    assert [r["game_id"] for r in rows[5]["history_lineage"]["season"]] == [2, 3, 4]
    assert [r["team_id"] for r in rows[5]["history_lineage"]["season"]] == [2, 4, 2]
    assert rows[5]["l3_avg_receiving_yards"] == 3
    assert rows[7]["season_games"] == 0


def test_label_cohort_and_leakage_probe():
    events = [event(1, receiving_yards=-10), event(2), event(3)]
    first = build(report_for(events))
    events[2].update(
        targets=500,
        receptions=600,
        receiving_yards=2000,
        receiving_tds=100,
        carries=40,
        rushing_yards=120,
        rushing_tds=3,
    )
    second = build(report_for(events))
    a, b = first["rows"][-1], second["rows"][-1]
    assert [r[LABEL_FIELD] for r in first["rows"]] == [-10, 0, 0]
    assert b[LABEL_FIELD] == 2000
    assert {k: a[k] for k in MODEL_INPUT_FIELDS} == {k: b[k] for k in MODEL_INPUT_FIELDS}
    assert a["history_lineage"] == b["history_lineage"]
    assert len(first["rows"]) == len(second["rows"]) == 3
    assert first["dataset_fingerprint"] != second["dataset_fingerprint"]


@pytest.mark.parametrize("field", parent.REPORT_FIELDS)
def test_missing_parent_report_field(report, field):
    del report[field]
    with pytest.raises(ValueError):
        build(report, [])


@pytest.mark.parametrize("field", parent.ACCEPTED_FIELDS)
def test_missing_accepted_field_even_with_rehashed_parent(report, field):
    del report["accepted_observations"][0][field]
    with pytest.raises(ValueError):
        build(resign(report), [])


@pytest.mark.parametrize("field", parent.EXCLUDED_FIELDS)
def test_excluded_schema_is_validated(report, field):
    report = report_for([event(1), event(2, player_id=None)])
    del report["excluded_observations"][0][field]
    with pytest.raises(ValueError):
        build(resign(report))


@pytest.mark.parametrize(
    "name,value",
    [
        ("research_contract_version", "wrong"),
        ("evaluation_class", "PIT"),
        ("snapshot_reconciled", False),
        ("snapshot_reconciled", 1),
        ("upstream_coverage", "CERTIFIED"),
        ("identity_verification", "INDEPENDENT"),
    ],
)
def test_parent_scope_and_assertions(report, name, value):
    report[name] = value
    with pytest.raises(ValueError):
        build(resign(report))


def test_fingerprint_mismatch_rejected(report):
    report["accepted_observations"][0]["receiving_yards"] += 1
    with pytest.raises(ValueError, match="fingerprint mismatch"):
        build(report)


@pytest.mark.parametrize(
    "field",
    [
        "selected_snapshots",
        "input_observations",
        "membership_rows",
        "accepted_observations",
        "excluded_observations",
    ],
)
@pytest.mark.parametrize("bad", [99, True, 1.0])
def test_reported_count_contradictions(report, field, bad):
    report["counts"][field] = bad
    with pytest.raises(ValueError):
        build(resign(report))


@pytest.mark.parametrize(
    "field",
    [
        "source_row_count",
        "supplied_rows",
        "accepted_observations",
        "excluded_observations",
        "source_id",
        "ingestion_run_id",
    ],
)
def test_snapshot_counts_and_scope_contradictions(report, field):
    report["snapshots"][0][field] += 1
    with pytest.raises(ValueError):
        build(resign(report))


@pytest.mark.parametrize("field", ["exclusions_by_reason", "hash_validation_counts"])
def test_nested_reported_count_contradictions(report, field):
    report["counts"][field][next(iter(report["counts"][field]))] = True
    with pytest.raises(ValueError):
        build(resign(report))


@pytest.mark.parametrize("field", parent.STAT_FIELDS)
@pytest.mark.parametrize("bad", [None, True, np.bool_(False), 1.0, "1", 2**31])
def test_invalid_statistics_with_recomputed_fingerprint(report, field, bad):
    report["accepted_observations"][0][field] = bad
    with pytest.raises(ValueError):
        build(resign(report) if not isinstance(bad, np.bool_) else report)


@pytest.mark.parametrize(
    "field,bad",
    [
        ("raw_player_stats_id", True),
        ("raw_ingestion_run_id", 0),
        ("selected_ingestion_run_id", 99),
        ("source_partition_season", 2023),
        ("source_record_hash", "bad"),
        ("source_game_id", ""),
        ("source_player_id", None),
        ("source_team", " "),
        ("source_season_type", "POST"),
        ("mapping_snapshot_id", "wrong"),
        ("mapping_inputs_fingerprint", "0" * 64),
        ("hash_validation", "verified"),
        ("source_first_observed_at", BASE.replace(tzinfo=None)),
        ("source_observed_at", BASE),
        ("raw_ingested_at", True),
        ("kickoff_at", BASE.replace(tzinfo=None)),
        ("season_phase", "postseason"),
        ("game_mapping_evidence_ids", []),
        ("player_mapping_evidence_ids", ["a", "a"]),
        ("team_mapping_evidence_ids", [""]),
    ],
)
def test_invalid_lineage_and_metadata(report, field, bad):
    report["accepted_observations"][0][field] = bad
    with pytest.raises(ValueError):
        build(resign(report))


def test_canonical_duplicate_rejected_even_without_source_duplicates(report):
    report["accepted_observations"][1]["game_id"] = report["accepted_observations"][0]["game_id"]
    with pytest.raises(ValueError, match="canonical player-game"):
        build(resign(report))


@pytest.mark.parametrize("field,value", [("kickoff_at", BASE), ("week", 2), ("season", 2025)])
def test_inconsistent_same_game_metadata(field, value):
    report = report_for([event(1), event(1, player_id=9)])
    report["accepted_observations"][1][field] = value
    if field == "season":
        # Season/partition contradiction must also fail closed.
        pattern = "season/partition"
    else:
        pattern = "game metadata"
    with pytest.raises(ValueError, match=pattern):
        build(resign(report))


def test_dr08_exclusions_never_enter_features_or_labels():
    report = report_for([event(1, player_id=None, receiving_yards=999), event(2)])
    result = build(report)
    assert len(result["rows"]) == 1 and result["rows"][0]["season_games"] == 0
    assert result["counts"]["dr08_excluded_observations"] == 1
    assert result["counts"]["maturity_excluded_observations"] == 0


def test_missing_and_negative_maturity_excluded_from_history_and_labels(report):
    evidence = maturity(report)[1:]
    evidence[0]["is_final"] = False
    evidence[0]["statistics_final"] = False
    evidence[1]["statistics_final"] = False
    result = build(report, evidence)
    assert len(result["rows"]) == 1
    assert result["rows"][0]["season_games"] == 0
    assert [r["exclusion_reason"] for r in result["maturity_exclusions"]] == [
        "MISSING_MATURITY_EVIDENCE",
        "GAME_NOT_FINAL",
        "STATISTICS_NOT_FINAL",
    ]
    assert all(tuple(r) == MATURITY_EXCLUDED_FIELDS for r in result["maturity_exclusions"])
    assert result["counts"]["maturity_excluded_observations"] == 3
    assert sum(result["counts"]["exclusions_by_reason"].values()) == 3


@pytest.mark.parametrize("field", MATURITY_FIELDS)
def test_maturity_required_fields(report, field):
    evidence = maturity(report)
    del evidence[0][field]
    with pytest.raises(ValueError):
        build(report, evidence)


@pytest.mark.parametrize("different", [False, True])
def test_duplicate_and_conflicting_maturity_assertions_rejected(report, different):
    evidence = maturity(report)
    evidence.append(dict(evidence[0], is_final=not different))
    with pytest.raises(ValueError, match="Duplicate or contradictory"):
        build(report, evidence)


@pytest.mark.parametrize(
    "field,bad",
    [
        ("game_id", 99),
        ("game_id", True),
        ("parent_research_fingerprint", "f" * 64),
        ("is_final", 1),
        ("is_final", "yes"),
        ("statistics_final", np.bool_(True)),
        ("statistics_final", None),
        ("evidence_reference", " "),
    ],
)
def test_maturity_scope_booleans_and_references(report, field, bad):
    evidence = maturity(report)
    evidence[0][field] = bad
    with pytest.raises(ValueError):
        build(report, evidence)


def test_revised_parent_requires_new_bound_maturity_assertions(report):
    evidence = maturity(report)
    report["accepted_observations"][0]["receiving_yards"] += 1
    with pytest.raises(ValueError, match="wrong research scope"):
        build(resign(report), evidence)


def test_game_scoped_evidence_covers_all_selected_players_in_that_exact_parent():
    report = report_for([event(1), event(1, player_id=9, team_id=3)])
    assert len(maturity(report)) == 1
    assert len(build(report)["rows"]) == 2
    assert {r["partition"] for r in build(report)["rows"]} == {"TRAIN"}


def test_temporal_boundaries_and_sequential_held_out_history():
    report = report_for([event(i) for i in range(1, 8)])
    rows = build(report)["rows"]
    assert [r["partition"] for r in rows] == [
        "TRAIN",
        "TRAIN",
        "VALIDATION",
        "VALIDATION",
        "TEST",
        "TEST",
        "TEST",
    ]
    assert [r["game_id"] for r in rows[-1]["history_lineage"]["l3"]] == [4, 5, 6]
    assert [r["game_id"] for r in rows[-1]["history_lineage"]["season"]] == [1, 2, 3, 4, 5, 6]


@pytest.mark.parametrize(
    "splits",
    [
        dict(training_end_at=BASE, validation_end_at=BASE),
        dict(training_end_at=BASE + timedelta(days=1), validation_end_at=BASE),
        dict(training_end_at=BASE.replace(tzinfo=None), validation_end_at=BASE + timedelta(days=1)),
        dict(training_end_at="2024-01-01", validation_end_at=BASE),
        {},
        dict(SPLITS, extra=1),
    ],
)
def test_invalid_split_configuration(report, splits):
    with pytest.raises(ValueError):
        build(report, splits=splits)


def test_equivalent_split_offsets_and_maturity_order_preserve_fingerprint(report):
    expected = build(report)
    offset = timezone(timedelta(hours=-6))
    assert (
        build(
            report, reversed(maturity(report)), {k: v.astimezone(offset) for k, v in SPLITS.items()}
        )
        == expected
    )


def test_population_coverage_undefined_and_label_counts():
    report = report_for([event(i, receiving_yards=-1 if i == 2 else 0) for i in range(1, 8)])
    result = build(report)
    assert result["counts"] == dict(
        accepted_dr08_observations=7,
        dr08_excluded_observations=0,
        maturity_eligible_observations=7,
        maturity_excluded_observations=0,
        dataset_rows=7,
        unique_players=1,
        unique_games=7,
        rows_by_season={"2024": 7},
        rows_by_partition={"TRAIN": 2, "VALIDATION": 2, "TEST": 3},
        exclusions_by_reason={
            "MISSING_MATURITY_EVIDENCE": 0,
            "GAME_NOT_FINAL": 0,
            "STATISTICS_NOT_FINAL": 0,
        },
        observed_zero_label_count=6,
        negative_label_count=1,
    )
    coverage = result["history_coverage"]
    assert [coverage[k] for k in HISTORY_COVERAGE_FIELDS[:-1]] == [1, 2, 2, 2]
    for window in WINDOW_SIZES:
        assert coverage["undefined_feature_counts"][f"{window}_avg_targets"] == 1
        assert coverage["undefined_feature_counts"][f"{window}_yards_per_target"] == 7


def test_empty_partitions_and_empty_or_fully_excluded_populations(report):
    result = build(
        report,
        splits=dict(training_end_at=OBSERVED, validation_end_at=OBSERVED + timedelta(days=1)),
    )
    assert result["counts"]["rows_by_partition"] == {"TRAIN": 4, "VALIDATION": 0, "TEST": 0}
    for supplied in (report, report_for([])):
        result = build(supplied, [])
        assert result["rows"] == []
        assert result["counts"]["rows_by_partition"] == dict.fromkeys(
            ("TRAIN", "VALIDATION", "TEST"), 0
        )
        assert all(n == 0 for n in result["history_coverage"]["undefined_feature_counts"].values())


@pytest.mark.parametrize(
    "change", ["label", "lineage", "split", "maturity_reference", "maturity_assertion"]
)
def test_fingerprint_sensitivity(report, change):
    first = build(report)
    evidence, splits = maturity(report), dict(SPLITS)
    if change in ("label", "lineage"):
        report["accepted_observations"][0][
            "receiving_yards" if change == "label" else "raw_ingested_at"
        ] = 4 if change == "label" else OBSERVED
        resign(report)
        evidence = maturity(report)
    elif change == "split":
        splits["training_end_at"] += timedelta(seconds=1)
    elif change == "maturity_reference":
        evidence[0]["evidence_reference"] = "new-evidence"
    else:
        evidence[0]["statistics_final"] = False
    result = build(report, evidence, splits)
    assert result["dataset_fingerprint"] != first["dataset_fingerprint"]
    assert result["dataset_fingerprint"] == build_source_record_hash(
        {k: v for k, v in result.items() if k != "dataset_fingerprint"}
    )


def test_input_ordering_input_immutability_and_fresh_outputs(report):
    events = [event(i) for i in range(1, 8)]
    expected_report = report_for(events)
    Random(42).shuffle(events)
    assert report_for(events) == expected_report
    assert build(report_for(events)) == build(expected_report)
    evidence, splits = maturity(report), dict(SPLITS)
    before = deepcopy((report, evidence, splits))
    result = build(report, evidence, splits)
    assert (report, evidence, splits) == before
    assert build(report, reversed(evidence)) == result
    assert (
        build_retrospective_receiving_yards_dataset(
            research_report=MappingProxyType(report),
            maturity_evidence=(MappingProxyType(r) for r in evidence),
            split_configuration=MappingProxyType(splits),
        )
        == result
    )
    result["rows"][1]["history_lineage"]["l3"][0]["source_record_hash"] = "changed"
    result["rows"][0]["game_mapping_evidence_ids"].append("changed")
    result["maturity_evidence"][0]["evidence_reference"] = "changed"
    assert (report, evidence, splits) == before
    assert build(report, evidence, splits) != result
    assert expected_report["evaluation_class"] == EVALUATION_CLASS


@pytest.mark.parametrize("count", [0, 1, 3, 5, 7])
def test_pa02_mathematical_regression_with_genuine_synthetic_clocks(count):
    events = [
        event(
            i, targets=i, receptions=i + 1, receiving_yards=-i, carries=i % 2, rushing_yards=3 * i
        )
        for i in range(1, count + 1)
    ]
    target = event(20)
    actual = build(report_for([*events, target]))["rows"][-1]
    # These synthetic clocks are fixture facts, never DR-09 production outputs.
    history = [
        dict(
            row,
            season_phase="regular",
            completed_at=row["kickoff_at"] + timedelta(hours=3),
            available_at=row["kickoff_at"] + timedelta(hours=4),
        )
        for row in events
    ]
    context = dict(
        game_id=20,
        player_id=8,
        team_id=2,
        season=2024,
        season_phase="regular",
        kickoff_at=target["kickoff_at"],
        information_cutoff_at=target["kickoff_at"] - timedelta(hours=1),
    )
    strict = calculate_player_pregame_rolling(history, [context])[0]
    assert {k: actual[k] for k in MODEL_INPUT_FIELDS} == {k: strict[k] for k in MODEL_INPUT_FIELDS}
