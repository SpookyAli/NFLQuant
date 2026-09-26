"""Offline integrity, exclusion, pairing, and reproducibility tests."""

from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from unittest.mock import MagicMock

import numpy as np
import pytest

from nfl_quant.features.team_game_pregame_context.definitions import (
    AVAILABILITY_PREDICTORS,
    QB_PREDICTORS,
)
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation import dataset as d
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation.definitions import (
    ADDED_COLUMNS,
    COHORTS,
    EXCLUSION_COLUMNS,
)


def prepare(inputs, cohort="primary"):
    return d.prepare_cohort(*inputs, COHORTS[cohort])


def missing(row, state="missing_source"):
    row["availability_coverage_status"] = state
    if state == "missing_source":
        row["availability_source_time_basis"] = state
    row.update(dict.fromkeys(AVAILABILITY_PREDICTORS))


def second_game(inputs):
    other = deepcopy(inputs)
    for rows in other:
        for row in rows:
            row["game_id"] = 2
            field = "kickoff_at" if "kickoff_at" in row else "target_kickoff_at"
            row[field] += timedelta(days=7)
    return [list(reversed(a + b)) for a, b in zip(inputs, other, strict=True)]


def test_population_arrays_order_and_no_mutation(inputs):
    before = deepcopy(inputs)
    rows, exclusions, summary = prepare(inputs)
    assert inputs == before
    assert len(rows) == 1 and exclusions == []
    for field, value in inputs[0][0].items():
        assert rows[0][field] == value
    assert rows[0]["home_context_source_fingerprint"] == "context-10"
    assert rows[0]["away_context_source_fingerprint"] == "context-20"
    control, treatment = d.paired_arrays(rows)
    assert control.shape == (1, 120) and treatment.shape == (1, 168)
    np.testing.assert_array_equal(control, treatment[:, :120])
    np.testing.assert_array_equal(treatment[0, 120:], [rows[0][f] for f in ADDED_COLUMNS])
    assert summary["matrix_games_by_season"]["2024"] == 1
    assert summary["eligible_games_by_season"]["2024"] == 1
    ordered, _, _ = prepare(second_game(inputs))
    assert [r["game_id"] for r in ordered] == [1, 2]


@pytest.mark.parametrize("index", [1, 2])
@pytest.mark.parametrize("mode", ["missing", "duplicate"])
def test_cardinality(inputs, index, mode):
    if mode == "missing":
        inputs[index].pop()
    else:
        inputs[index].append(deepcopy(inputs[index][0]))
    with pytest.raises(ValueError):
        prepare(inputs)


@pytest.mark.parametrize(
    "field,value",
    [
        ("game_id", 999),
        ("team_id", 999),
        ("opponent_team_id", 999),
        ("is_home", False),
        ("is_home", 1),
        ("season", 2023),
        ("feature_version", "wrong"),
        ("target_kickoff_at", None),
        ("source_fingerprint", ""),
        ("target_venue_id", 999),
        ("game_venue_source_fingerprint", "different-venue-reference"),
        *((field, "wrong") for field in d.UPSTREAM_VERSIONS),
        *((field, "") for field in d.UPSTREAM_FINGERPRINT_FIELDS),
    ],
)
def test_context_identity(inputs, field, value):
    inputs[1][0][field] = value
    with pytest.raises(ValueError):
        prepare(inputs)


@pytest.mark.parametrize("index", [1, 2])
@pytest.mark.parametrize("mode", ["naive", "different"])
def test_kickoff(inputs, index, mode):
    row = inputs[index][0]
    row["target_kickoff_at"] = (
        row["target_kickoff_at"].replace(tzinfo=None)
        if mode == "naive"
        else row["target_kickoff_at"] + timedelta(seconds=1)
    )
    with pytest.raises(ValueError):
        prepare(inputs)


@pytest.mark.parametrize(
    "field,value",
    [
        ("game_id", 999),
        ("season", 2023),
        ("feature_version", "wrong"),
        ("source_fingerprint", None),
        ("venue_id", None),
        ("venue_elevation_m", None),
        ("venue_elevation_m", np.nan),
        ("venue_elevation_m", np.inf),
        ("venue_elevation_m", "10"),
        ("venue_elevation_m", True),
        ("international_venue_flag", None),
        ("international_venue_flag", 1),
        ("international_venue_flag", "false"),
    ],
)
def test_venue(inputs, field, value):
    inputs[2][0][field] = value
    with pytest.raises(ValueError):
        prepare(inputs)


@pytest.mark.parametrize("field", d.TEAM_TRAVEL_PREDICTORS)
@pytest.mark.parametrize("value", [None, np.nan, np.inf, "1", True])
def test_travel_invalid(inputs, field, value):
    inputs[1][0][field] = value
    with pytest.raises(ValueError):
        prepare(inputs)


@pytest.mark.parametrize(
    "field,value",
    [("distance_from_home_anchor_km", -1), ("absolute_timezone_shift_from_home_anchor_hours", 1)],
)
def test_travel_relations(inputs, field, value):
    inputs[1][0][field] = value
    with pytest.raises(ValueError):
        prepare(inputs)


@pytest.mark.parametrize("state", ["missing_source", "no_eligible_pregame_rows"])
@pytest.mark.parametrize("sides", [1, 2])
def test_exclusions_and_summary(inputs, state, sides):
    for row in inputs[1][:sides]:
        missing(row, state)
    rows, exclusions, summary = prepare(inputs)
    assert rows == [] and len(exclusions) == sides
    assert all(tuple(r) == EXCLUSION_COLUMNS and r["reason"] == state for r in exclusions)
    assert summary["excluded_games_by_season"]["2024"] == 1
    assert summary["excluded_games_by_season_reason"] == [dict(season=2024, reason=state, games=1)]
    assert summary["exclusion_side_records"] == sides
    assert summary["context_null_counts"]["candidate"]["2024"]["home_listed_player_count"] == 1
    assert summary["context_null_counts"]["eligible"]["2024"]["home_listed_player_count"] == 0
    assert (
        sum(x["team_rows"] for x in summary["candidate_distributions"]["qb1_resolution_status"])
        == 2
    )


@pytest.mark.parametrize("field", AVAILABILITY_PREDICTORS)
@pytest.mark.parametrize("value", [None, np.nan, np.inf, -1, True, "1"])
def test_present_availability_invalid(inputs, field, value):
    inputs[1][0][field] = value
    with pytest.raises(ValueError):
        prepare(inputs)


@pytest.mark.parametrize("state", ["missing_source", "no_eligible_pregame_rows"])
@pytest.mark.parametrize("mutation", ["basis", "nonnull"])
def test_malformed_missing(inputs, state, mutation):
    row = inputs[1][0]
    missing(row, state)
    row["availability_source_time_basis" if mutation == "basis" else AVAILABILITY_PREDICTORS[0]] = (
        "observed_at" if mutation == "basis" else 0
    )
    with pytest.raises(ValueError):
        prepare(inputs)


@pytest.mark.parametrize("cohort", ["primary", "sensitivity"])
@pytest.mark.parametrize(
    "basis", ["observed_at", "week_aligned_backfill", "missing_source", "unknown"]
)
def test_earlier_forbidden_bases(inputs, cohort, basis):
    inputs[1][0]["availability_source_time_basis"] = basis
    with pytest.raises(ValueError):
        prepare(inputs, cohort)


def modern(inputs):
    for rows in inputs:
        for row in rows:
            row["season"] = 2025
            field = "kickoff_at" if "kickoff_at" in row else "target_kickoff_at"
            row[field] = row[field].replace(year=2025)
    for row in inputs[1]:
        row["availability_source_time_basis"] = "week_aligned_backfill"


def test_modern_sensitivity(inputs):
    modern(inputs)
    assert len(prepare(inputs, "sensitivity")[0]) == 1
    assert prepare(inputs)[0] == []
    missing(inputs[1][0])
    assert len(prepare(inputs, "sensitivity")[1]) == 1


@pytest.mark.parametrize("basis", ["source_modified", "observed_at"])
def test_modern_forbidden(inputs, basis):
    modern(inputs)
    inputs[1][0]["availability_source_time_basis"] = basis
    with pytest.raises(ValueError):
        prepare(inputs, "sensitivity")


@pytest.mark.parametrize(
    "status,count,player", [("resolved", 1, 100), ("missing", 0, None), ("ambiguous", 2, None)]
)
def test_qb_nullable(inputs, status, count, player):
    row = inputs[1][0]
    row.update(qb1_resolution_status=status, qb1_candidate_count=count, qb1_player_id=player)
    for field in QB_PREDICTORS:
        if field != "team_qb1_changes_season_prior":
            row[field] = None
    rows, exclusions, _ = prepare(inputs)
    assert len(rows) == 1 and exclusions == []
    _, treatment = d.paired_arrays(rows)
    assert rows[0]["home_qb1_prior_team_games"] is None
    assert np.isnan(treatment[0, 120 + ADDED_COLUMNS.index("home_qb1_prior_team_games")])


@pytest.mark.parametrize(
    "field,value",
    [
        ("qb1_resolution_status", "invalid"),
        ("qb1_candidate_count", 0),
        ("qb1_candidate_count", True),
        ("qb1_player_id", None),
        ("team_qb1_changes_season_prior", None),
        ("team_qb1_changes_season_prior", -1),
        ("qb1_prior_team_games", "3"),
        ("qb1_prior_team_games", np.inf),
        ("qb1_changed_from_previous_game", 2),
        ("qb1_season_share_prior", 1.1),
    ],
)
def test_qb_invalid(inputs, field, value):
    inputs[1][0][field] = value
    with pytest.raises(ValueError):
        prepare(inputs)


def test_rest_cold_start(inputs):
    for field in ("rest_hours_since_previous_kickoff", "short_rest_flag", "extended_rest_flag"):
        inputs[1][0][field] = None
    rows, exclusions, _ = prepare(inputs)
    assert exclusions == []
    _, treatment = d.paired_arrays(rows)
    assert rows[0]["home_games_in_prior_14_days"] == 0
    assert np.isnan(
        treatment[0, 120 + ADDED_COLUMNS.index("home_rest_hours_since_previous_kickoff")]
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("rest_hours_since_previous_kickoff", None),
        ("short_rest_flag", None),
        ("extended_rest_flag", 1),
        ("rest_hours_since_previous_kickoff", 0),
        ("rest_hours_since_previous_kickoff", np.inf),
        ("games_in_prior_14_days", -1),
        ("games_in_prior_21_days", None),
        ("games_in_prior_21_days", True),
    ],
)
def test_rest_invalid(inputs, field, value):
    inputs[1][0][field] = value
    with pytest.raises(ValueError):
        prepare(inputs)


def test_integrity_before_exclusion(inputs):
    missing(inputs[1][0])
    inputs[1][1]["distance_from_home_anchor_km"] = None
    with pytest.raises(ValueError):
        prepare(inputs)


@pytest.mark.parametrize("field", ADDED_COLUMNS)
@pytest.mark.parametrize("value", [np.inf, "1", object()])
def test_arrays_reject_invalid(inputs, field, value):
    rows = prepare(inputs)[0]
    rows[0][field] = value
    with pytest.raises(ValueError):
        d.paired_arrays(rows)


@pytest.mark.parametrize(
    "field",
    [
        "venue_elevation_m",
        "international_venue_flag",
        "home_listed_player_count",
        "away_distance_from_home_anchor_km",
        "home_team_qb1_changes_season_prior",
        "away_games_in_prior_14_days",
    ],
)
def test_arrays_required_null(inputs, field):
    rows = prepare(inputs)[0]
    rows[0][field] = None
    with pytest.raises(ValueError):
        d.paired_arrays(rows)


@pytest.mark.parametrize(
    "field",
    [
        "source_fingerprint",
        "game_venue_source_fingerprint",
        "home_context_source_fingerprint",
        "away_context_source_fingerprint",
        "target_home_margin",
        "game_id",
        *ADDED_COLUMNS,
    ],
)
def test_fingerprint_semantic_mutation(inputs, field):
    rows = prepare(inputs)[0]
    original = d.experiment_fingerprint(rows, COHORTS["primary"])
    value = rows[0][field]
    rows[0][field] = (
        value + "-changed"
        if isinstance(value, str)
        else (not value if isinstance(value, bool) else value + 1)
    )
    assert d.experiment_fingerprint(rows, COHORTS["primary"]) != original


def test_fingerprint_order_clocks_and_cohort(inputs):
    rows = prepare(second_game(inputs))[0]
    cohort = COHORTS["primary"]
    original = d.experiment_fingerprint(rows, cohort)
    assert original == d.experiment_fingerprint(rows[::-1], cohort)
    for row in rows:
        row.update(created_at="later", updated_at="later", id=99)
    assert original == d.experiment_fingerprint(rows, cohort)
    for field in ("name", "temporal_standard", "temporal_limitations"):
        assert original != d.experiment_fingerprint(rows, replace(cohort, **{field: "changed"}))
    rows[0]["home_qb1_prior_team_games"] = None
    assert original != d.experiment_fingerprint(rows, cohort)


@pytest.mark.parametrize(
    "loader,table,version",
    [
        (d.load_pregame_context_rows, "team_game_pregame_context", d.CONTEXT_VERSION),
        (d.load_game_venue_rows, "game_venue_context", d.GAME_VENUE_VERSION),
    ],
)
def test_read_loaders(loader, table, version):
    connection = MagicMock()
    connection.execute.return_value.mappings.return_value = [{"game_id": 1}]
    assert loader(connection, (2024,)) == [{"game_id": 1}]
    statement, params = connection.execute.call_args.args
    sql = str(statement)
    assert f"FROM features.{table}" in sql
    assert "JOIN models.game_feature_matrix" in sql
    assert "m.game_status = 'final'" in sql and "m.target_home_margin IS NOT NULL" in sql
    assert "m.season IN" in sql and "ORDER BY m.kickoff_at, m.game_id" in sql
    assert params == dict(matrix_version="game_matrix_v1", seasons=[2024], feature_version=version)
    assert not any(
        table in sql
        for table in (
            "features.team_game_qb_context",
            "features.team_game_availability",
            "features.team_game_rest_context",
            "features.team_game_travel_context",
        )
    )


def test_empty_arrays():
    control, treatment = d.paired_arrays([])
    assert control.shape == (0, 120) and treatment.shape == (0, 168)


def test_distinct_context_values_and_side_mapping(inputs):
    for index, row in enumerate(inputs[1]):
        for j, field in enumerate(AVAILABILITY_PREDICTORS):
            row[field] = 10 * index + j
        row["distance_from_home_anchor_km"] = 100 * index + 17
        row["timezone_shift_from_home_anchor_hours"] = -index
        row["absolute_timezone_shift_from_home_anchor_hours"] = index
    rows = prepare(inputs)[0]
    control, treatment = d.paired_arrays(rows)
    expected = [inputs[2][0][f] for f in d.GAME_VENUE_COLUMNS]
    expected += [row[f] for row in inputs[1] for f in d.TEAM_CONTEXT_PREDICTORS]
    np.testing.assert_array_equal(treatment[0, 120:], expected)
    np.testing.assert_array_equal(control, treatment[:, :120])


def test_lineage_uses_game_venue_hash_not_venue_reference(inputs):
    assert inputs[2][0]["source_fingerprint"] != inputs[2][0]["venue_source_fingerprint"]
    assert len(prepare(inputs)[0]) == 1
    inputs[1][0]["game_venue_source_fingerprint"] = inputs[2][0]["venue_source_fingerprint"]
    with pytest.raises(ValueError, match="lineage"):
        prepare(inputs)


@pytest.mark.parametrize(
    "field,value",
    [
        ("game_status", "scheduled"),
        ("target_home_margin", None),
        ("matrix_version", "game_matrix_v2"),
        ("season", 2025),
    ],
)
def test_matrix_selection(inputs, field, value):
    inputs[0][0][field] = value
    assert prepare(inputs)[0] == []


def test_unknown_coverage_is_integrity_failure(inputs):
    inputs[1][0]["availability_coverage_status"] = "unknown"
    with pytest.raises(ValueError):
        prepare(inputs)


@pytest.mark.parametrize(
    "field",
    ["EXPERIMENT_VERSION", "GAME_MODEL_MATRIX_VERSION", "CONTEXT_VERSION", "GAME_VENUE_VERSION"],
)
def test_fingerprint_global_versions(inputs, monkeypatch, field):
    rows = prepare(inputs)[0]
    original = d.experiment_fingerprint(rows, COHORTS["primary"])
    monkeypatch.setattr(d, field, "changed")
    assert d.experiment_fingerprint(rows, COHORTS["primary"]) != original


def test_mixed_candidate_and_eligible_summary(inputs):
    combined = second_game(inputs)
    missing(next(r for r in combined[1] if r["game_id"] == 2 and r["is_home"]))
    eligible, exclusions, summary = prepare(combined)
    assert [r["game_id"] for r in eligible] == [1]
    assert [r["game_id"] for r in exclusions] == [2]
    assert summary["matrix_games_by_season"]["2024"] == 2
    assert summary["eligible_games_by_season"]["2024"] == 1
    assert summary["excluded_games_by_season"]["2024"] == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("qb1_prior_team_games", np.int64(3)),
        ("qb1_prior_team_games", np.int32(3)),
        ("rest_hours_since_previous_kickoff", np.float32(168.1)),
        ("rest_hours_since_previous_kickoff", np.float64(168.1)),
    ],
)
def test_numpy_preparation_fingerprint_equivalence(inputs, field, value):
    native = deepcopy(inputs)
    native[1][0][field] = value.item()
    inputs[1][0][field] = value
    numpy_rows = prepare(inputs)[0]
    native_rows = prepare(native)[0]
    assert isinstance(numpy_rows[0][f"home_{field}"], type(value))
    assert d.experiment_fingerprint(numpy_rows, COHORTS["primary"]) == d.experiment_fingerprint(
        native_rows, COHORTS["primary"]
    )


def test_fingerprint_numpy_payload_and_null_preservation(inputs):
    inputs[1][0]["qb1_prior_team_games"] = None
    for field in ("rest_hours_since_previous_kickoff", "short_rest_flag", "extended_rest_flag"):
        inputs[1][1][field] = None
    native_rows = prepare(inputs)[0]
    numpy_rows = deepcopy(native_rows)
    for field in ("game_id", *ADDED_COLUMNS, "target_home_margin"):
        value = numpy_rows[0][field]
        if isinstance(value, bool):
            numpy_rows[0][field] = np.bool_(value)
        elif isinstance(value, int):
            numpy_rows[0][field] = np.int64(value)
        elif isinstance(value, float):
            numpy_rows[0][field] = np.float64(value)
    before = deepcopy(numpy_rows)
    expected = d.experiment_fingerprint(native_rows, COHORTS["primary"])
    assert d.experiment_fingerprint(numpy_rows, COHORTS["primary"]) == expected
    assert d.experiment_fingerprint(numpy_rows, COHORTS["primary"]) == expected
    assert numpy_rows == before
    assert numpy_rows[0]["home_qb1_prior_team_games"] is None
    assert numpy_rows[0]["away_rest_hours_since_previous_kickoff"] is None
    numpy_rows[0]["updated_at"] = "irrelevant clock"
    assert d.experiment_fingerprint(numpy_rows, COHORTS["primary"]) == expected
    numpy_rows[0]["target_home_margin"] += np.int64(1)
    assert d.experiment_fingerprint(numpy_rows, COHORTS["primary"]) != expected
