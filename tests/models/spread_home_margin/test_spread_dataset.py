"""Strict predictor/label boundaries and deterministic training data provenance."""

from datetime import timedelta
from unittest.mock import MagicMock

import numpy as np
import pytest

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MATRIX_STORAGE_NAMES,
    MODEL_FEATURE_COLUMNS,
    MODEL_METADATA_COLUMNS,
)
from nfl_quant.models.spread_home_margin.dataset import (
    DATA_FIELDS,
    LOAD_TRAINING_SQL,
    feature_array,
    load_training_rows,
    prepare_training_rows,
    training_data_fingerprint,
)


def test_only_logical_predictors(spread_row_factory):
    row = spread_row_factory()
    row.update(
        target_total_points="not a feature",
        target_home_margin="not a feature",
        game_id="metadata",
        spread_line="ignored extra input",
    )
    features = feature_array([row])
    assert features.shape == (1, 120)
    assert features.dtype == np.float64
    assert features[0, 0] == 0.0
    assert not set(MODEL_FEATURE_COLUMNS) & set(MODEL_METADATA_COLUMNS)
    assert "target_home_margin" not in MODEL_FEATURE_COLUMNS
    assert "target_total_points" not in MODEL_FEATURE_COLUMNS


@pytest.mark.parametrize("value", [None, float("nan"), np.float64("nan"), True, False, 0, 1.5])
def test_allowed_predictors(spread_row_factory, value):
    row = spread_row_factory()
    row[MODEL_FEATURE_COLUMNS[2]] = value
    array = feature_array([row])
    if value is None or np.isnan(value):
        assert np.isnan(array[0, 2])
    else:
        assert array[0, 2] == float(value)


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), "1.2", [], {}, 1j])
def test_invalid_predictors(spread_row_factory, value):
    row = spread_row_factory()
    row[MODEL_FEATURE_COLUMNS[2]] = value
    with pytest.raises(ValueError, match="predictor"):
        feature_array([row])


def test_missing_logical_field_rejected(spread_row_factory):
    row = spread_row_factory()
    logical = next(iter(MATRIX_STORAGE_NAMES))
    row[MATRIX_STORAGE_NAMES[logical]] = row.pop(logical)
    with pytest.raises(ValueError, match="missing logical predictor"):
        feature_array([row])


def test_labeled_final_filter_and_sort(spread_row_factory):
    rows = [
        spread_row_factory(3),
        spread_row_factory(2),
        spread_row_factory(4, game_status="scheduled"),
        spread_row_factory(5, target_home_margin=None),
        spread_row_factory(6, matrix_version="other"),
        spread_row_factory(7, season=2021),
    ]
    assert [row["game_id"] for row in prepare_training_rows(rows, [2018])] == [2, 3]
    rows[0]["kickoff_at"] -= timedelta(days=1)
    assert [row["game_id"] for row in prepare_training_rows(rows, [2018])] == [3, 2]


@pytest.mark.parametrize("target", [float("nan"), float("inf"), "2", True])
def test_invalid_labels(spread_row_factory, target):
    with pytest.raises(ValueError, match="target_home_margin"):
        prepare_training_rows([spread_row_factory(target_home_margin=target)], [2018])


def test_duplicate_and_naive_time_rejected(spread_row_factory):
    row = spread_row_factory()
    with pytest.raises(ValueError, match="Duplicate"):
        prepare_training_rows([row, row], [2018])
    row["kickoff_at"] = row["kickoff_at"].replace(tzinfo=None)
    with pytest.raises(ValueError, match="timezone-aware"):
        prepare_training_rows([row], [2018])


def test_fingerprint_contract(spread_rows):
    original = training_data_fingerprint(spread_rows)
    assert len(original) == 64
    assert training_data_fingerprint(list(reversed(spread_rows))) == original
    spread_rows[0].update(
        created_at="irrelevant", updated_at="irrelevant", game_feature_matrix_id=999
    )
    assert training_data_fingerprint(spread_rows) == original
    for field, value in (
        ("game_id", 999),
        ("source_fingerprint", "f" * 64),
        ("target_home_margin", 100),
    ):
        changed = [dict(row) for row in spread_rows]
        changed[0][field] = value
        assert training_data_fingerprint(changed) != original


def test_loader_sql_boundary_and_physical_names(spread_row_factory):
    sql = str(LOAD_TRAINING_SQL)
    assert "FROM models.game_feature_matrix" in sql
    assert "m.game_status = 'final'" in sql
    assert "m.target_home_margin IS NOT NULL" in sql
    assert "m.matrix_version = :matrix_version" in sql
    assert "ORDER BY m.kickoff_at, m.game_id" in sql
    for forbidden in (
        "JOIN",
        "raw.",
        "core.",
        "features.",
        "target_total_points",
        "spread_line",
        "total_line",
        "moneyline",
        "odds",
        "home_score",
        "away_score",
    ):
        assert forbidden not in sql
    for physical in MATRIX_STORAGE_NAMES.values():
        assert physical in sql
    row = spread_row_factory()
    connection = MagicMock()
    connection.execute.return_value.mappings.return_value.all.return_value = [
        {f"c{index}": row[field] for index, field in enumerate(DATA_FIELDS)}
    ]
    loaded = load_training_rows(connection, [2018])
    assert loaded == [row]
    assert connection.execute.call_args.args[1]["matrix_version"] == GAME_MODEL_MATRIX_VERSION
