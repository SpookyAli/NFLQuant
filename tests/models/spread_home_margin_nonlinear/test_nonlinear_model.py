"""Controlled algorithm substitution and train-only preprocessing contracts."""

import ast
from pathlib import Path

import joblib
import numpy as np
import pytest
from sklearn.ensemble import HistGradientBoostingRegressor

from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.spread_home_margin import dataset
from nfl_quant.models.spread_home_margin import model as v1_model
from nfl_quant.models.spread_home_margin_nonlinear import artifact, evaluation, runner
from nfl_quant.models.spread_home_margin_nonlinear.definitions import (
    HGB_PARAMETERS,
    SPREAD_HOME_MARGIN_NONLINEAR_VERSION,
)
from nfl_quant.models.spread_home_margin_nonlinear.model import build_pipeline


def test_exact_contract_and_fresh_pipeline():
    assert SPREAD_HOME_MARGIN_NONLINEAR_VERSION == "spread_home_margin_hgb_v1"
    assert dict(HGB_PARAMETERS) == {
        "loss": "squared_error",
        "learning_rate": 0.05,
        "max_iter": 200,
        "max_leaf_nodes": 15,
        "min_samples_leaf": 20,
        "l2_regularization": 1.0,
        "early_stopping": False,
        "random_state": 42,
    }
    assert len(MODEL_FEATURE_COLUMNS) == 120
    assert not any(
        any(s in c for s in ("target", "market", "matchup", "team_id"))
        for c in MODEL_FEATURE_COLUMNS
    )
    first, second, reference = build_pipeline(), build_pipeline(), v1_model.build_pipeline()
    assert list(first.named_steps) == ["imputer", "scaler", "hgb"]
    for name in first.named_steps:
        assert first.named_steps[name] is not second.named_steps[name]
    for name in ("imputer", "scaler"):
        assert type(first[name]) is type(reference[name])
        assert joblib.hash(first[name].get_params()) == joblib.hash(reference[name].get_params())
    assert type(first["hgb"]) is HistGradientBoostingRegressor
    assert {k: first["hgb"].get_params()[k] for k in HGB_PARAMETERS} == dict(HGB_PARAMETERS)
    assert evaluation.build_v1_pipeline is v1_model.build_pipeline
    for name in (
        "load_training_rows",
        "prepare_training_rows",
        "feature_array",
        "target_array",
        "training_data_fingerprint",
    ):
        assert getattr(runner, name) is getattr(dataset, name)
    for path in Path(runner.__file__).parent.glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert "spread_home_margin_v2" not in (node.module or "")


def test_nonconstant_candidate_fit_and_missing_inputs():
    # Enough observations to exercise real tree splits at the fixed minimum leaf size.
    rng = np.random.default_rng(9)
    x = rng.normal(size=(100, 120))
    x[::5, 1] = np.nan
    y = np.where(x[:, 0] > 0, 7.0, -7.0)
    model = build_pipeline().fit(x, y)
    assert model["hgb"].n_iter_ == 200
    assert model["hgb"].do_early_stopping_ is False
    assert model["hgb"].n_features_in_ == 121
    assert np.isfinite(model[:-1].transform(x)).all()
    assert np.ptp(model.predict(x)) > 0


def test_row_filtering_matches_v1(nonlinear_rows):
    extras = [
        dict(nonlinear_rows[0], game_id=50, game_status="scheduled"),
        dict(nonlinear_rows[0], game_id=51, target_home_margin=None),
        dict(nonlinear_rows[0], game_id=52, matrix_version="different"),
    ]
    mixed = nonlinear_rows + extras
    assert dataset.prepare_training_rows(mixed, [2018, 2019, 2020]) == nonlinear_rows
    assert evaluation.evaluate_walk_forward(mixed, [2018, 2019, 2020]) == (
        evaluation.evaluate_walk_forward(nonlinear_rows, [2018, 2019, 2020])
    )


def test_unfitted_artifact_rejected(tmp_path, nonlinear_rows):
    result = runner.run_nonlinear_from_rows(
        nonlinear_rows,
        [2018, 2019, 2020],
        output_dir=tmp_path / "reports",
        artifact_dir=tmp_path / "artifacts",
    )
    saved = artifact.load_artifact(result.artifact_path)
    assert saved["hgb_parameters"] == dict(HGB_PARAMETERS)
    values = artifact.predict_home_margins(saved, nonlinear_rows[::-1])
    assert all(type(value) is float for value in values)
    assert len(values) == len(nonlinear_rows)
    assert values == artifact.predict_home_margins(saved, nonlinear_rows)[::-1]
    saved["fitted_pipeline"] = build_pipeline()
    with pytest.raises(ValueError, match="not fitted"):
        artifact.validate_artifact(saved)
