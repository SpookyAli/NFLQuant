from copy import deepcopy
from datetime import timedelta, timezone

import pytest

from nfl_quant.features.team_game_pregame_context.builder import build_rows
from nfl_quant.features.team_game_pregame_context.definitions import (
    AVAILABILITY_PREDICTORS,
    FIELDS,
    QB_PREDICTORS,
)


def test_population_order_and_contract(inputs):
    second = deepcopy(inputs)
    for rows in second:
        for row in rows:
            row["game_id"] = 2
    combined = [b + a for a, b in zip(inputs, second, strict=True)]
    rows = build_rows(*combined)
    assert [(r["game_id"], r["is_home"]) for r in rows] == [
        (1, True),
        (1, False),
        (2, True),
        (2, False),
    ]
    assert all(tuple(r) == FIELDS for r in rows)
    assert "venue_elevation_m" not in rows[0]
    assert rows[0]["availability_source_time_basis"] == "week_aligned_backfill"
    assert build_rows(*(list(reversed(r)) for r in combined)) == rows


@pytest.mark.parametrize("source", range(1, 6))
@pytest.mark.parametrize("operation", ["missing", "duplicate", "version", "kickoff", "season"])
def test_source_failures(inputs, source, operation):
    row = inputs[source][0]
    if operation == "missing":
        inputs[source].pop(0)
    elif operation == "duplicate":
        inputs[source].append(dict(row))
    elif operation == "version":
        row["feature_version"] = "wrong"
    elif operation == "kickoff":
        row["target_kickoff_at"] += timedelta(seconds=1)
    elif source == 1:
        inputs[0][0]["season"] = 2024
    else:
        row["season"] = 2024
    with pytest.raises(ValueError):
        build_rows(*inputs)


@pytest.mark.parametrize("source", range(1, 5))
@pytest.mark.parametrize(
    "field,value", [("team_id", 99), ("opponent_team_id", 99), ("is_home", False)]
)
def test_orientation(inputs, source, field, value):
    inputs[source][0][field] = value
    with pytest.raises(ValueError):
        build_rows(*inputs)


@pytest.mark.parametrize("state,count", [("missing", 0), ("ambiguous", 2)])
def test_unresolved_qb_nulls(inputs, state, count):
    qb = inputs[1][0]
    qb.update(qb1_resolution_status=state, qb1_candidate_count=count, qb1_player_id=None)
    for f in QB_PREDICTORS:
        if f != "team_qb1_changes_season_prior":
            qb[f] = None
    row = build_rows(*inputs)[0]
    assert row["qb1_player_id"] is None
    assert row["qb1_resolution_status"] == state
    assert all(row[f] is None for f in QB_PREDICTORS if f != "team_qb1_changes_season_prior")


@pytest.mark.parametrize("coverage", ["missing_source", "no_eligible_pregame_rows"])
def test_missing_availability(inputs, coverage):
    inputs[2][0].update(
        coverage_status=coverage,
        source_time_basis=("missing_source" if coverage == "missing_source" else "source_modified"),
    )
    inputs[2][0].update(dict.fromkeys(AVAILABILITY_PREDICTORS))
    row = build_rows(*inputs)[0]
    assert all(row[f] is None for f in AVAILABILITY_PREDICTORS)


def test_cold_start(inputs):
    inputs[3][0].update(
        rest_hours_since_previous_kickoff=None,
        short_rest_flag=None,
        extended_rest_flag=None,
        games_in_prior_14_days=0,
        games_in_prior_21_days=0,
    )
    row = build_rows(*inputs)[0]
    assert row["rest_hours_since_previous_kickoff"] is None
    assert row["short_rest_flag"] is None and row["extended_rest_flag"] is None
    assert row["games_in_prior_14_days"] == 0


@pytest.mark.parametrize(
    "source,field,value",
    [
        (1, "qb1_candidate_count", 0),
        (1, "qb1_resolution_status", "unknown"),
        (1, "qb1_season_share_prior", 1.1),
        (1, "qb1_prior_team_games", -1),
        (2, "listed_player_count", None),
        (2, "report_out_count", -1),
        (3, "games_in_prior_14_days", -1),
        (4, "distance_from_home_anchor_km", None),
        (4, "distance_from_home_anchor_km", -1),
        (4, "distance_from_home_anchor_km", float("inf")),
        (4, "timezone_shift_from_home_anchor_hours", float("nan")),
        (4, "absolute_timezone_shift_from_home_anchor_hours", 2),
        (4, "target_venue_id", 99),
        (4, "game_venue_source_fingerprint", "wrong"),
    ],
)
def test_semantic_failures(inputs, source, field, value):
    inputs[source][0][field] = value
    with pytest.raises(ValueError):
        build_rows(*inputs)


@pytest.mark.parametrize(
    "source,field,value",
    [
        (1, "qb1_prior_team_games", 5),
        (1, "source_fingerprint", "b" * 64),
        (2, "source_time_basis", "observed_at"),
        (4, "anchor_venue_id", 44),
    ],
)
def test_fingerprint_semantic_changes(inputs, source, field, value):
    before = build_rows(*inputs)[0]["source_fingerprint"]
    inputs[source][0][field] = value
    assert build_rows(*inputs)[0]["source_fingerprint"] != before


def test_clocks_excluded_and_timestamp_normalized(inputs):
    before = build_rows(*inputs)
    for rows in inputs:
        for row in rows:
            row.update(created_at="different", updated_at="different", observed_at="different")
            for f in ("kickoff_at", "target_kickoff_at"):
                if f in row:
                    row[f] = row[f].astimezone(timezone(timedelta(hours=-5)))
    assert build_rows(*inputs) == before


@pytest.mark.parametrize("source", range(1, 6))
def test_all_upstream_fingerprints_participate(inputs, source):
    before = build_rows(*inputs)[0]["source_fingerprint"]
    inputs[source][0]["source_fingerprint"] = "b" * 64
    if source == 5:
        for row in inputs[4]:
            row["game_venue_source_fingerprint"] = "b" * 64
    assert build_rows(*inputs)[0]["source_fingerprint"] != before


@pytest.mark.parametrize(
    "field,value",
    [
        ("game_status", "cancelled"),
        ("kickoff_at", None),
        ("home_team_id", None),
        ("away_team_id", 10),
    ],
)
def test_ineligible_targets(inputs, field, value):
    inputs[0][0][field] = value
    assert build_rows(*inputs) == []


def test_modern_qb_cross_partition_snapshot(cross_partition_inputs):
    rows = build_rows(*cross_partition_inputs)
    assert len(rows) == 2
    for row, qb in zip(rows, cross_partition_inputs[1], strict=True):
        assert row["season"] == 2026
        assert qb["source_era"] == "snapshot" and qb["source_partition_season"] == 2025
        assert qb["source_snapshot_at"] < row["target_kickoff_at"]
        assert row["qb_source_fingerprint"] == qb["source_fingerprint"]
        assert "source_partition_season" not in row


def test_cross_partition_does_not_relax_target_season(cross_partition_inputs):
    cross_partition_inputs[0][0]["season"] = 2025
    with pytest.raises(ValueError, match="mismatch"):
        build_rows(*cross_partition_inputs)


def test_availability_exact_values_and_upstream_totals(inputs):
    expected = dict(
        listed_player_count=40,
        report_status_known_count=12,
        report_out_count=1,
        report_doubtful_count=2,
        report_questionable_count=3,
        practice_status_known_count=22,
        practice_dnp_count=4,
        practice_limited_count=5,
        practice_full_count=6,
    )
    for row in build_rows(*inputs):
        assert {f: row[f] for f in AVAILABILITY_PREDICTORS} == expected
    for source in inputs[2]:
        assert source["listed_player_count"] == source["selected_player_rows"] == 40
        assert source["report_status_known_count"] == sum(
            source[f]
            for f in (
                "report_out_count",
                "report_doubtful_count",
                "report_questionable_count",
                "report_note_count",
            )
        )
        assert source["practice_status_known_count"] == sum(
            source[f]
            for f in (
                "practice_dnp_count",
                "practice_limited_count",
                "practice_full_count",
                "practice_note_count",
            )
        )
        assert 0 <= source["report_status_known_count"] <= source["listed_player_count"]
        assert 0 <= source["practice_status_known_count"] <= source["listed_player_count"]
