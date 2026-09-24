import inspect
from unittest.mock import MagicMock

import pytest

from nfl_quant.features.team_game_pregame_context import validation
from nfl_quant.features.team_game_pregame_context.builder import build_rows
from nfl_quant.features.team_game_pregame_context.definitions import (
    AVAILABILITY_PREDICTORS,
    DIAGNOSTIC_FIELDS,
    FIELDS,
    TEAM_CONTEXT_PREDICTORS,
    UPSTREAM_FINGERPRINT_FIELDS,
    VERSION,
)
from nfl_quant.ingestion.hashing import build_source_record_hash


def independently_stored_rows(inputs):
    """Explicit expected integration fixture; never invoke the integrated builder."""
    game = inputs[0][0]
    venue = inputs[5][0]
    output = []
    availability_values = dict(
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
    for home, team, opponent in ((True, 10, 20), (False, 20, 10)):
        qb, availability, rest, travel = [
            next(r for r in rows if r["team_id"] == team) for rows in inputs[1:5]
        ]
        row = dict(
            game_id=game["game_id"],
            team_id=team,
            opponent_team_id=opponent,
            is_home=home,
            season=game["season"],
            target_kickoff_at=game["kickoff_at"],
            feature_version=VERSION,
            qb_context_feature_version="qb_starter_context_v1",
            availability_feature_version="team_game_availability_v1",
            rest_context_feature_version="team_game_rest_context_v1",
            travel_context_feature_version="team_game_travel_context_v1",
            game_venue_feature_version="game_venue_context_v1",
            qb1_player_id=qb["qb1_player_id"],
            qb1_resolution_status=qb["qb1_resolution_status"],
            qb1_candidate_count=qb["qb1_candidate_count"],
            availability_coverage_status="present",
            availability_source_time_basis=availability["source_time_basis"],
            anchor_venue_id=31,
            target_venue_id=32,
            qb1_changed_from_previous_game=qb["qb1_changed_from_previous_game"],
            qb1_prior_team_games=qb["qb1_prior_team_games"],
            qb1_prior_season_games=qb["qb1_prior_season_games"],
            qb1_consecutive_team_games=qb["qb1_consecutive_team_games"],
            team_qb1_changes_season_prior=qb["team_qb1_changes_season_prior"],
            qb1_season_share_prior=qb["qb1_season_share_prior"],
            **availability_values,
            rest_hours_since_previous_kickoff=168.0,
            short_rest_flag=False,
            extended_rest_flag=False,
            games_in_prior_14_days=1,
            games_in_prior_21_days=2,
            distance_from_home_anchor_km=10.0,
            timezone_shift_from_home_anchor_hours=-1.0,
            absolute_timezone_shift_from_home_anchor_hours=1.0,
            qb_source_fingerprint=qb["source_fingerprint"],
            availability_source_fingerprint=availability["source_fingerprint"],
            rest_source_fingerprint=rest["source_fingerprint"],
            travel_source_fingerprint=travel["source_fingerprint"],
            game_venue_source_fingerprint=venue["source_fingerprint"],
        )
        assert set(row) == set(FIELDS) - {"source_fingerprint"}
        row["source_fingerprint"] = build_source_record_hash(row)
        output.append(row)
    return output


def test_modern_qb_cross_partition_snapshot(cross_partition_inputs):
    rows = independently_stored_rows(cross_partition_inputs)
    report = validation.validate_rows(*cross_partition_inputs, rows)
    assert report["violation_count"] == 0, report["violations"]
    assert report["expected_team_rows"] == report["stored_team_rows"] == 2
    assert all(r["season"] == 2026 for r in rows)
    assert all(r["source_partition_season"] == 2025 for r in cross_partition_inputs[1])


def test_cross_partition_does_not_relax_target_season(cross_partition_inputs):
    rows = independently_stored_rows(cross_partition_inputs)
    cross_partition_inputs[0][0]["season"] = 2025
    report = validation.validate_rows(*cross_partition_inputs, rows)
    assert report["violation_count"] > 0
    assert any("season mismatch" in v for v in report["violations"])


def test_exact_availability_values_from_independent_fixture(inputs):
    rows = independently_stored_rows(inputs)
    expected = (40, 12, 1, 2, 3, 22, 4, 5, 6)
    for row in rows:
        assert tuple(row[f] for f in AVAILABILITY_PREDICTORS) == expected
    assert validation.validate_rows(*inputs, rows)["violation_count"] == 0


@pytest.mark.parametrize("field", AVAILABILITY_PREDICTORS)
def test_nonnull_availability_mutation_detected_by_name(inputs, field):
    rows = independently_stored_rows(inputs)
    rows[0][field] += 100
    report = validation.validate_rows(*inputs, rows)
    assert any(f"{field} mismatch" in v for v in report["violations"])


def test_report_and_independence(inputs):
    rows = build_rows(*inputs)
    rows[0]["updated_at"] = inputs[0][0]["kickoff_at"]
    report = validation.validate_rows(*inputs, rows)
    assert report["violation_count"] == 0
    assert report["target_games"] == 1
    assert report["expected_team_rows"] == report["stored_team_rows"] == 2
    assert report["rows_by_season"] == {2025: 2}
    assert report["qb_resolution_distribution"] == {"resolved": 2}
    assert report["availability_coverage_distribution"] == {"present": 2}
    assert report["availability_source_time_basis_distribution"] == {"week_aligned_backfill": 2}
    assert report["predictor_null_counts"] == dict.fromkeys(TEAM_CONTEXT_PREDICTORS, 0)
    assert report["max_updated_at"] == rows[0]["updated_at"]
    source = inspect.getsource(validation)
    assert "import build_rows" not in source and "import publisher" not in source


@pytest.mark.parametrize("field", TEAM_CONTEXT_PREDICTORS)
def test_each_predictor_mutation(inputs, field):
    rows = build_rows(*inputs)
    rows[0][field] = None
    report = validation.validate_rows(*inputs, rows)
    assert any(field in v for v in report["violations"])


@pytest.mark.parametrize("mutation", ["fingerprint", "missing", "extra", "duplicate", "lineage"])
def test_corruption(inputs, mutation):
    rows = build_rows(*inputs)
    if mutation == "fingerprint":
        rows[0]["source_fingerprint"] = "wrong"
    elif mutation == "missing":
        rows.pop()
    elif mutation == "extra":
        rows.append(dict(rows[0], team_id=99))
    elif mutation == "duplicate":
        rows.append(dict(rows[0]))
    else:
        inputs[4][0]["game_venue_source_fingerprint"] = "wrong"
    assert validation.validate_rows(*inputs, rows)["violation_count"] > 0


def test_readonly_snapshot(inputs, monkeypatch):
    stored = build_rows(*inputs)
    for name, data in zip(
        (
            "load_games",
            "load_qb",
            "load_availability",
            "load_rest",
            "load_travel",
            "load_venue",
            "load_stored",
        ),
        [*inputs, stored],
        strict=True,
    ):
        monkeypatch.setattr(validation.repository, name, MagicMock(return_value=data))
    engine = MagicMock()
    report = validation.validate_pregame_context(engine, [2025, 2025])
    assert report["requested_seasons"] == [2025]
    assert report["violation_count"] == 0
    engine.connect.return_value.execution_options.assert_called_once_with(
        isolation_level="REPEATABLE READ"
    )
    connection = engine.connect.return_value.execution_options.return_value.__enter__.return_value
    assert str(connection.execute.call_args.args[0]) == "SET TRANSACTION READ ONLY"


@pytest.mark.parametrize(
    "field",
    (
        *DIAGNOSTIC_FIELDS,
        *UPSTREAM_FINGERPRINT_FIELDS,
        "opponent_team_id",
        "is_home",
        "season",
        "target_kickoff_at",
        "qb_context_feature_version",
        "availability_feature_version",
        "rest_context_feature_version",
        "travel_context_feature_version",
        "game_venue_feature_version",
    ),
)
def test_identity_diagnostics_and_provenance_mutations(inputs, field):
    rows = build_rows(*inputs)
    rows[0][field] = None
    assert validation.validate_rows(*inputs, rows)["violation_count"] > 0


@pytest.mark.parametrize("source", range(1, 6))
@pytest.mark.parametrize("duplicate", [False, True])
def test_independent_source_cardinality(inputs, source, duplicate):
    rows = build_rows(*inputs)
    if duplicate:
        inputs[source].append(dict(inputs[source][0]))
    else:
        inputs[source].pop(0)
    assert validation.validate_rows(*inputs, rows)["violation_count"] > 0


def test_semantic_nulls_pass_and_zero_imputation_fails(inputs):
    inputs[1][0].update(
        qb1_player_id=None,
        qb1_resolution_status="missing",
        qb1_candidate_count=0,
        qb1_season_share_prior=None,
    )
    inputs[2][0].update(coverage_status="missing_source", source_time_basis="missing_source")
    inputs[2][0].update(dict.fromkeys(AVAILABILITY_PREDICTORS))
    inputs[3][0].update(
        rest_hours_since_previous_kickoff=None,
        short_rest_flag=None,
        extended_rest_flag=None,
        games_in_prior_14_days=0,
        games_in_prior_21_days=0,
    )
    rows = build_rows(*inputs)
    report = validation.validate_rows(*inputs, rows)
    assert report["violation_count"] == 0
    assert report["predictor_null_counts"]["listed_player_count"] == 1
    rows[0]["listed_player_count"] = 0
    assert validation.validate_rows(*inputs, rows)["violation_count"] > 0
