"""Synthetic integrity checks; no database or model fitting."""

import hashlib
import json
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta, timezone
from unittest.mock import Mock

import numpy as np
import pytest
from sqlalchemy.dialects import postgresql

from nfl_quant.models.spread_home_margin import dataset as baseline
from nfl_quant.models.spread_home_margin_elo_context_ablation import dataset as d
from nfl_quant.models.spread_home_margin_elo_context_ablation.definitions import CONTROL_COLUMNS


def test_valid_join_summary_and_immutability(population, cohort):
    original = deepcopy(population)
    matrix, elo = population
    rows, summary = d.prepare_cohort(matrix, elo, cohort)
    assert population == original
    assert len(rows) == 1
    assert rows[0] == {
        **matrix[0],
        "home_pregame_elo_rating": elo[0]["pregame_elo_rating"],
        "away_pregame_elo_rating": elo[1]["pregame_elo_rating"],
        "home_elo_source_fingerprint": "elo-11-1",
        "away_elo_source_fingerprint": "elo-11-2",
    }
    assert summary == {
        "matrix_games": 1,
        "joined_games": 1,
        "elo_team_rows": 2,
        "cold_start_team_rows": 0,
        "matrix_games_by_season": {"2018": 1},
        "joined_games_by_season": {"2018": 1},
    }
    assert json.loads(json.dumps(summary)) == summary


def test_multigame_multiseason_shuffle(population, cohort):
    matrix, elo = population
    second_matrix, second_elo = deepcopy(population)
    second_matrix[0].update(game_id=12, season=2019, source_fingerprint="matrix-12")
    second_matrix[0]["kickoff_at"] += timedelta(days=364)
    for row in second_elo:
        row.update(game_id=12, season=2019, target_kickoff_at=second_matrix[0]["kickoff_at"])
    matrix += second_matrix
    elo += second_elo
    cohort = replace(cohort, seasons=(2018, 2019))
    rows, summary = d.prepare_cohort(matrix, elo, cohort)
    assert d.prepare_cohort(matrix[::-1], elo[::-1], cohort) == (rows, summary)
    assert [row["game_id"] for row in rows] == [11, 12]
    assert summary["matrix_games"] == summary["joined_games"] == 2
    assert summary["elo_team_rows"] == 4
    assert (
        summary["matrix_games_by_season"]
        == summary["joined_games_by_season"]
        == {
            "2018": 1,
            "2019": 1,
        }
    )
    assert d.experiment_fingerprint(rows, cohort.seasons) == d.experiment_fingerprint(
        rows[::-1], cohort.seasons
    )


@pytest.mark.parametrize("kind", ["missing", "extra", "duplicate", "wrong_team"])
def test_bad_team_population(population, cohort, kind):
    matrix, elo = population
    if kind == "missing":
        elo.pop()
    elif kind == "extra":
        elo.append({**elo[0], "team_id": 3})
    elif kind == "duplicate":
        elo[1] = dict(elo[0])
    else:
        elo[1]["team_id"] = 3
    with pytest.raises(ValueError, match="two Elo|wrong Elo team"):
        d.prepare_cohort(matrix, elo, cohort)


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize(
    "field,value",
    [
        ("feature_version", "wrong"),
        ("opponent_team_id", 99),
        ("season", 2019),
        ("season_phase", "postseason"),
        ("week", 2),
        ("neutral_site", 0),
        ("neutral_site", None),
        ("neutral_site", "false"),
        ("source_fingerprint", ""),
        ("source_fingerprint", None),
        ("source_fingerprint", " "),
        ("source_fingerprint", 123),
        ("is_home", 1),
        ("is_home", "True"),
    ],
)
def test_bad_elo_metadata(population, cohort, side, field, value):
    matrix, elo = population
    elo[side][field] = value
    with pytest.raises(ValueError):
        d.prepare_cohort(matrix, elo, cohort)


@pytest.mark.parametrize("side", [0, 1])
def test_wrong_orientation(population, cohort, side):
    matrix, elo = population
    elo[side]["is_home"] = not elo[side]["is_home"]
    with pytest.raises(ValueError, match="orientation"):
        d.prepare_cohort(matrix, elo, cohort)


@pytest.mark.parametrize(
    "field",
    [
        "feature_version",
        "opponent_team_id",
        "season",
        "season_phase",
        "week",
        "neutral_site",
        "source_fingerprint",
        "is_home",
        "target_kickoff_at",
        "pregame_elo_rating",
        "games_prior",
        "season_games_prior",
    ],
)
def test_missing_elo_field(population, cohort, field):
    matrix, elo = population
    del elo[0][field]
    with pytest.raises(ValueError):
        d.prepare_cohort(matrix, elo, cohort)


def test_neutral_disagreement(population, cohort):
    matrix, elo = population
    elo[0]["neutral_site"] = True
    with pytest.raises(ValueError, match="neutral_site disagreement"):
        d.prepare_cohort(matrix, elo, cohort)


@pytest.mark.parametrize("value", [False, True])
def test_neutral_elo_pair_only(population, cohort, value):
    matrix, elo = population
    # Matrix numeric features remain the frozen baseline's responsibility.
    for row in elo:
        row["neutral_site"] = value
    assert len(d.prepare_cohort(matrix, elo, cohort)[0]) == 1


@pytest.mark.parametrize("kind", ["mismatch", "naive", "missing"])
def test_bad_elo_kickoff(population, cohort, kind):
    matrix, elo = population
    kickoff = elo[0]["target_kickoff_at"]
    elo[0]["target_kickoff_at"] = {
        "mismatch": kickoff + timedelta(seconds=1),
        "naive": kickoff.replace(tzinfo=None),
        "missing": None,
    }[kind]
    with pytest.raises(ValueError, match="kickoff"):
        d.prepare_cohort(matrix, elo, cohort)


def test_equal_instant_different_offset(population, cohort):
    matrix, elo = population
    expected = d.prepare_cohort(matrix, elo, cohort)
    elo[0]["target_kickoff_at"] = elo[0]["target_kickoff_at"].astimezone(
        timezone(timedelta(hours=-6))
    )
    assert d.prepare_cohort(matrix, elo, cohort) == expected


@pytest.mark.parametrize("value", [None, "", " ", 5])
def test_missing_matrix_fingerprint(population, cohort, value):
    matrix, elo = population
    matrix[0]["source_fingerprint"] = value
    with pytest.raises(ValueError, match="source_fingerprint"):
        d.prepare_cohort(matrix, elo, cohort)


def test_absent_matrix_fingerprint(population, cohort):
    matrix, elo = population
    del matrix[0]["source_fingerprint"]
    with pytest.raises(ValueError, match="source_fingerprint"):
        d.prepare_cohort(matrix, elo, cohort)


@pytest.mark.parametrize("kind", ["same_team", "null_team", "duplicate", "naive", "phase"])
def test_invalid_matrix_metadata(population, cohort, kind):
    matrix, elo = population
    if kind == "same_team":
        matrix[0]["away_team_id"] = matrix[0]["home_team_id"]
    elif kind == "null_team":
        matrix[0]["home_team_id"] = None
    elif kind == "duplicate":
        matrix.append(dict(matrix[0]))
    elif kind == "naive":
        matrix[0]["kickoff_at"] = matrix[0]["kickoff_at"].replace(tzinfo=None)
    else:
        matrix[0]["season_phase"] = "preseason"
    with pytest.raises(ValueError):
        d.prepare_cohort(matrix, elo, cohort)


def test_missing_requested_season(population, cohort):
    with pytest.raises(ValueError, match="Every requested season"):
        d.prepare_cohort(*population, replace(cohort, seasons=(2018, 2019)))


@pytest.mark.parametrize(
    "field,value",
    [
        ("game_status", "scheduled"),
        ("matrix_version", "other"),
        ("season", 2017),
        ("target_home_margin", None),
    ],
)
def test_baseline_selection_preserved(population, cohort, field, value):
    matrix, elo = population
    ignored = {**matrix[0], "game_id": 99, field: value}
    assert d.prepare_cohort([*matrix, ignored], elo, cohort) == d.prepare_cohort(
        matrix, elo, cohort
    )


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize(
    "value", [None, True, False, np.bool_(True), "1500", np.nan, np.inf, -np.inf]
)
def test_invalid_ratings(population, cohort, side, value):
    matrix, elo = population
    elo[side]["pregame_elo_rating"] = value
    with pytest.raises(ValueError, match="rating"):
        d.prepare_cohort(matrix, elo, cohort)


def test_cold_start_kept_and_counted(population, cohort):
    matrix, elo = population
    for row in elo:
        row.update(pregame_elo_rating=1500.0, games_prior=0, season_games_prior=0)
    rows, summary = d.prepare_cohort(matrix, elo, cohort)
    assert summary["cold_start_team_rows"] == 2
    assert len(rows) == 1
    assert d.paired_arrays(rows)[1][0, -2:].tolist() == [1500.0, 1500.0]
    assert "games_prior" not in rows[0]
    assert "season_games_prior" not in rows[0]


@pytest.mark.parametrize(
    "changes",
    [
        {"games_prior": 0, "season_games_prior": 0, "pregame_elo_rating": 1500.01},
        {"games_prior": 0, "season_games_prior": 1, "pregame_elo_rating": 1500.0},
        {"games_prior": -1},
        {"season_games_prior": -1},
        {"games_prior": True},
        {"season_games_prior": False},
        {"games_prior": np.bool_(False)},
        {"games_prior": 12.0},
        {"season_games_prior": 0.0},
        {"games_prior": "12"},
        {"games_prior": None},
        {"season_games_prior": 13},
    ],
)
def test_invalid_diagnostics(population, cohort, changes):
    matrix, elo = population
    elo[0].update(changes)
    with pytest.raises(ValueError):
        d.prepare_cohort(matrix, elo, cohort)


def test_numpy_numeric_values(population, cohort):
    matrix, elo = population
    elo[0].update(
        games_prior=np.int64(12),
        season_games_prior=np.int64(0),
        pregame_elo_rating=np.float64(1511.123),
    )
    rows, _ = d.prepare_cohort(matrix, elo, cohort)
    assert rows[0]["home_pregame_elo_rating"] == 1511.123
    assert len(d.experiment_fingerprint(rows, cohort.seasons)) == 64


def test_paired_arrays_exact_shared_block(population, cohort, monkeypatch):
    matrix, elo = population
    matrix[0][CONTROL_COLUMNS[0]] = None
    matrix[0][CONTROL_COLUMNS[1]] = np.nan
    rows, _ = d.prepare_cohort(matrix, elo, cohort)
    rows[0].update(elo_difference=100, games_prior=99, postgame_elo_rating=2000)
    spy = Mock(wraps=baseline.feature_array)
    monkeypatch.setattr(d, "feature_array", spy)
    control, treatment = d.paired_arrays(rows)
    spy.assert_called_once_with(rows)
    assert control.shape == (1, 120)
    assert treatment.shape == (1, 122)
    np.testing.assert_array_equal(treatment[:, :120], control)
    np.testing.assert_array_equal(control, baseline.feature_array(rows))
    assert np.isnan(control[0, :2]).all()
    assert treatment[0, 120] == elo[0]["pregame_elo_rating"]
    assert treatment[0, 121] == elo[1]["pregame_elo_rating"]


@pytest.mark.parametrize("value", [None, True, "1500", np.nan, np.inf])
def test_arrays_reject_invalid_appended_rating(population, cohort, value):
    rows, _ = d.prepare_cohort(*population, cohort)
    rows[0]["home_pregame_elo_rating"] = value
    with pytest.raises(ValueError):
        d.paired_arrays(rows)


def test_empty_arrays():
    control, treatment = d.paired_arrays([])
    assert control.shape == (0, 120)
    assert treatment.shape == (0, 122)


def test_loader_single_read_query(population):
    connection = Mock()
    connection.execute.return_value.mappings.return_value = population[1]
    assert d.load_elo_context_rows(connection, (2018, 2019)) == population[1]
    connection.execute.assert_called_once()
    statement, parameters = connection.execute.call_args.args
    sql = " ".join(str(statement).lower().split())
    assert sql.startswith("select e.* from features.team_game_elo_context as e")
    for fragment in (
        "join models.game_feature_matrix as m on m.game_id = e.game_id",
        "m.matrix_version = :matrix_version",
        "m.season in",
        "m.game_status = 'final'",
        "m.target_home_margin is not null",
        "e.feature_version = :elo_context_version",
        "order by e.game_id, e.team_id",
    ):
        assert fragment in sql
    assert "core.game" not in sql
    assert not {"insert", "update", "delete", "create"}.intersection(sql.split())
    assert parameters == {
        "matrix_version": "game_matrix_v1",
        "seasons": [2018, 2019],
        "elo_context_version": "team_game_elo_context_v1",
    }
    compiled = statement.params(**parameters).compile(
        dialect=postgresql.dialect(), compile_kwargs={"render_postcompile": True}
    )
    assert compiled.params["seasons_1"] == 2018
    assert compiled.params["seasons_2"] == 2019
    assert d.load_training_rows is baseline.load_training_rows
    connection.commit.assert_not_called()


def test_fingerprint_independent_payload(population, cohort):
    rows, _ = d.prepare_cohort(*population, cohort)
    payload = {
        "experiment_version": "spread_home_margin_elo_context_ablation_v1",
        "matrix_version": "game_matrix_v1",
        "elo_context_version": "team_game_elo_context_v1",
        "control_feature_columns": list(CONTROL_COLUMNS),
        "treatment_feature_columns": [
            *CONTROL_COLUMNS,
            "home_pregame_elo_rating",
            "away_pregame_elo_rating",
        ],
        "requested_seasons": [2018],
        "target_name": "target_home_margin",
        "eligible_games": [
            [11, "matrix-11", "elo-11-1", "elo-11-2", 1532.123456789, 1478.987654321, 7.0]
        ],
    }
    expected = hashlib.sha256(
        json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    assert d.experiment_fingerprint(rows, cohort.seasons) == expected


@pytest.mark.parametrize(
    "field,value",
    [
        ("game_id", 22),
        ("source_fingerprint", "different"),
        ("home_elo_source_fingerprint", "different"),
        ("away_elo_source_fingerprint", "different"),
        ("home_pregame_elo_rating", 1532.123456790),
        ("away_pregame_elo_rating", 1478.987654322),
        ("target_home_margin", 8),
    ],
)
def test_fingerprint_semantic_changes(population, cohort, field, value):
    rows, _ = d.prepare_cohort(*population, cohort)
    before = d.experiment_fingerprint(rows, cohort.seasons)
    rows[0][field] = value
    assert d.experiment_fingerprint(rows, cohort.seasons) != before


@pytest.mark.parametrize(
    "attribute,value",
    [
        ("EXPERIMENT_VERSION", "other"),
        ("GAME_MODEL_MATRIX_VERSION", "other"),
        ("ELO_CONTEXT_VERSION", "other"),
        ("CONTROL_COLUMNS", CONTROL_COLUMNS[::-1]),
        ("TREATMENT_COLUMNS", CONTROL_COLUMNS),
        ("SPREAD_TARGET", "another_target"),
    ],
)
def test_fingerprint_contract_changes(population, cohort, monkeypatch, attribute, value):
    rows, _ = d.prepare_cohort(*population, cohort)
    rows[0]["another_target"] = rows[0]["target_home_margin"]
    before = d.experiment_fingerprint(rows, cohort.seasons)
    monkeypatch.setattr(d, attribute, value)
    assert d.experiment_fingerprint(rows, cohort.seasons) != before


def test_fingerprint_seasons_and_ignored_fields(population, cohort):
    rows, _ = d.prepare_cohort(*population, cohort)
    before = d.experiment_fingerprint(rows, cohort.seasons)
    assert d.experiment_fingerprint(rows, (2018, 2019)) != before
    rows[0].update(
        created_at="tomorrow",
        updated_at="later",
        database_url="unused",
        control_predicted_home_margin=99,
        treatment_predicted_home_margin=100,
    )
    assert d.experiment_fingerprint(rows, cohort.seasons) == before
