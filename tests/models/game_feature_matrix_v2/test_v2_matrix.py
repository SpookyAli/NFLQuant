"""Independent matrix contracts, source rejection, parity, and migration SQL."""

import copy
import importlib.util
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations

from nfl_quant.models.game_feature_matrix.builder import build_matrix_row as build_v1
from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.game_feature_matrix_v2 import builder, publisher, repository, validation
from nfl_quant.models.game_feature_matrix_v2.definitions import (
    MODEL_FEATURE_COLUMNS_V2,
    QB_CONTEXT_FEATURE_COLUMNS,
)


def v1_args(source):
    return {k: source[k] for k in ("game", "home", "away", "result", "pair_count")}


def test_contract_pivot_missing_and_provenance(v2_source_factory):
    assert len(MODEL_FEATURE_COLUMNS) == 120
    assert len(MODEL_FEATURE_COLUMNS_V2) == 132
    assert MODEL_FEATURE_COLUMNS_V2[:120] == MODEL_FEATURE_COLUMNS
    assert QB_CONTEXT_FEATURE_COLUMNS[:6] == (
        "home_qb1_changed_from_previous_game",
        "home_qb1_prior_team_games",
        "home_qb1_prior_season_games",
        "home_qb1_consecutive_team_games",
        "home_team_qb1_changes_season_prior",
        "home_qb1_season_share_prior",
    )
    assert QB_CONTEXT_FEATURE_COLUMNS[6:] == tuple(
        f.replace("home_", "away_", 1) for f in QB_CONTEXT_FEATURE_COLUMNS[:6]
    )
    source = v2_source_factory()
    source["home_qb"]["updated_at"] += timedelta(days=1)
    row = builder.build_matrix_row(**source)
    assert row["home_qb1_prior_team_games"] is None
    assert row["home_team_qb1_changes_season_prior"] == 0
    assert (
        row["source_max_updated_at"]
        == row["qb_source_max_updated_at"]
        == source["home_qb"]["updated_at"]
    )
    original = build_v1(**v1_args(source))
    assert not validation.validate_parity([original], [row])
    report = validation.validate_matrix([source], [row], [original])
    assert not report["violations"]
    source["home_qb"]["updated_at"] += timedelta(days=1)
    revised = builder.build_matrix_row(**source)
    assert revised["source_fingerprint"] == row["source_fingerprint"]
    source["away_qb"]["qb1_prior_team_games"] = 9
    assert builder.build_matrix_row(**source)["source_fingerprint"] != row["source_fingerprint"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("team_id", 99),
        ("opponent_team_id", 99),
        ("game_id", 99),
        ("is_home", False),
        ("feature_version", "wrong"),
        ("target_kickoff_at", None),
        ("qb1_resolution_status", "starter"),
        ("team_qb1_changes_season_prior", None),
        ("qb1_prior_team_games", -1),
        ("qb1_changed_from_previous_game", 2),
        ("qb1_season_share_prior", 1.1),
        ("qb1_season_share_prior", float("inf")),
    ],
)
def test_bad_qb_source_rejected(v2_source_factory, field, value):
    source = v2_source_factory()
    source["home_qb"][field] = value
    with pytest.raises(ValueError):
        builder.build_matrix_row(**source)


@pytest.mark.parametrize(
    "field,value",
    [("home_qb", None), ("away_qb", None), ("qb_pair_count", 3), ("home", None), ("pair_count", 1)],
)
def test_missing_pairs_rejected(v2_source_factory, field, value):
    source = v2_source_factory()
    source[field] = value
    with pytest.raises(ValueError):
        builder.build_matrix_row(**source)


@pytest.mark.parametrize(
    "field", [MODEL_FEATURE_COLUMNS[4], "target_home_margin", "target_total_points"]
)
def test_shared_parity_drift(v2_source_factory, field):
    source = v2_source_factory()
    v1, v2 = build_v1(**v1_args(source)), builder.build_matrix_row(**source)
    v2[field] = 99
    assert any(field in v["violation"] for v in validation.validate_parity([v1], [v2]))


def test_independent_validator_corruption_and_noop(monkeypatch, v2_source_factory):
    source = v2_source_factory()
    row = builder.build_matrix_row(**source)
    v1 = build_v1(**v1_args(source))
    monkeypatch.setattr(builder, "build_matrix_row", lambda **kw: pytest.fail("builder called"))
    assert not validation.validate_matrix([source], [row], [v1])["violations"]
    for field, value in (
        ("source_fingerprint", "bad"),
        ("source_max_updated_at", None),
        ("qb_context_feature_version", "bad"),
        ("home_qb1_prior_team_games", -1),
    ):
        altered = {**row, field: value}
        assert validation.validate_matrix([source], [altered], [v1])["violations"]
    assert validation.validate_matrix([source], [row, row], [v1])["violations"]
    row["updated_at"] = source["home"]["updated_at"]
    before = validation.no_op_snapshot([row])
    assert before == validation.no_op_snapshot([copy.deepcopy(row)])
    row["updated_at"] += timedelta(seconds=1)
    assert before != validation.no_op_snapshot([row])


def test_v2_only_guard_batched_upsert_and_publisher(monkeypatch, v2_source_factory):
    source = v2_source_factory()
    row = builder.build_matrix_row(**source)
    conn = MagicMock()
    conn.execute.return_value.rowcount = 0
    assert repository.upsert_matrix_rows(conn, [row]) == 0
    sql = str(conn.execute.call_args.args[0])
    assert "ON CONFLICT (game_id, matrix_version)" in sql
    assert "IS DISTINCT FROM EXCLUDED.qb_source_max_updated_at" in sql
    assert "updated_at = CURRENT_TIMESTAMP" in sql
    with pytest.raises(ValueError, match="V2"):
        repository.upsert_matrix_rows(conn, [build_v1(**v1_args(source))])
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.return_value = connection
    monkeypatch.setattr(publisher, "load_matrix_sources", lambda c, **kw: [source])
    write = MagicMock(return_value=0)
    monkeypatch.setattr(publisher, "upsert_matrix_rows", write)
    result = publisher.publish_game_model_matrix_v2(engine, [2018], 1)
    assert result.matrix_rows == 1 and result.rows_changed == 0
    connection.execution_options.assert_called_once_with(isolation_level="REPEATABLE READ")


def test_migration_additive_nullable_and_reversible():
    path = (
        Path(__file__).resolve().parents[3]
        / "migrations/versions/0013_add_qb_context_to_game_matrix.py"
    )
    spec = importlib.util.spec_from_file_location("matrix_v2_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.down_revision == "b8d2e4f690a1"
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        migration.upgrade()
        migration.downgrade()
    sql = output.getvalue()
    assert "CREATE TABLE" not in sql and "DROP TABLE" not in sql
    assert "NOT NULL" not in sql and "UPDATE " not in sql and "DELETE " not in sql
    for column in QB_CONTEXT_FEATURE_COLUMNS:
        assert f"ADD COLUMN {column}" in sql and f"DROP COLUMN {column}" in sql
        assert f"{column} IS NULL OR" in sql
    assert "home_qb1_changed_from_previous_game SMALLINT" in sql
    assert "home_qb1_prior_team_games INTEGER" in sql
    assert "home_qb1_season_share_prior DOUBLE PRECISION" in sql
    assert "qb_source_max_updated_at TIMESTAMP WITH TIME ZONE" in sql
