"""Explicit nine-pair formulas across all three windows and unchanged scaled inputs."""

import joblib
import numpy as np
import pytest
from sklearn.base import clone
from sklearn.exceptions import NotFittedError

from nfl_quant.features.team_game_pregame_pbp.definitions import WINDOWS
from nfl_quant.models.game_feature_matrix.definitions import (
    MODEL_FEATURE_COLUMNS,
    MODEL_TARGET_COLUMNS,
)
from nfl_quant.models.spread_home_margin.model import build_pipeline as build_v1_pipeline
from nfl_quant.models.spread_home_margin_v2.definitions import (
    MATCHUP_INDICES,
    MATCHUP_INTERACTION_COLUMNS,
    MATCHUP_METRIC_PAIRS,
)
from nfl_quant.models.spread_home_margin_v2.matchup import MatchupInteractionTransformer
from nfl_quant.models.spread_home_margin_v2.model import build_pipeline


def test_matchup_contract():
    assert WINDOWS == ("l3", "l5", "season")
    assert tuple(MATCHUP_METRIC_PAIRS) == (
        "epa_per_play",
        "success_rate",
        "explosive_rate",
        "dropback_rate",
        "neutral_dropback_rate",
        "plays_per_drive",
        "avg_game_clock_seconds_between_plays",
        "plays_per_game",
        "drives_per_game",
    )
    assert len(MATCHUP_METRIC_PAIRS) == 9
    expected = tuple(
        f"matchup_interaction_{window}_{metric}"
        for window in WINDOWS
        for metric in MATCHUP_METRIC_PAIRS
    )
    assert MATCHUP_INTERACTION_COLUMNS == expected
    assert len(set(expected)) == 27
    assert len({index for indices in MATCHUP_INDICES for index in indices}) == 108
    for window in WINDOWS:
        for offense, defense in MATCHUP_METRIC_PAIRS.values():
            for side in ("home", "away"):
                assert f"{side}_{window}_{offense}" in MODEL_FEATURE_COLUMNS
                assert f"{side}_{window}_{defense}" in MODEL_FEATURE_COLUMNS
    used = [MODEL_FEATURE_COLUMNS[index] for indices in MATCHUP_INDICES for index in indices]
    assert not set(used) & set(MODEL_TARGET_COLUMNS)
    assert not any(
        token in name for name in used for token in ("team_id", "game_id", "odds", "spread_line")
    )


@pytest.mark.parametrize("window", WINDOWS)
@pytest.mark.parametrize("metric", tuple(MATCHUP_METRIC_PAIRS))
def test_every_formula_and_preserved_indicators(window, metric):
    offense, defense = MATCHUP_METRIC_PAIRS[metric]
    x = np.zeros((2, 123))
    x[:, 120:] = [[10, 20, 30], [40, 50, 60]]
    for name, values in (
        (f"home_{window}_{offense}", [2, 4]),
        (f"away_{window}_{defense}", [3, 11]),
        (f"away_{window}_{offense}", [5, 13]),
        (f"home_{window}_{defense}", [7, 17]),
    ):
        x[:, MODEL_FEATURE_COLUMNS.index(name)] = values
    before = x.copy()
    transformer = MatchupInteractionTransformer()
    result = transformer.fit_transform(x)
    assert result.shape == (2, 150)
    np.testing.assert_array_equal(result[:, :123], before)
    np.testing.assert_array_equal(x, before)
    index = MATCHUP_INTERACTION_COLUMNS.index(f"matchup_interaction_{window}_{metric}")
    np.testing.assert_array_equal(result[:, 123 + index], [2 * 3 - 5 * 7, 4 * 11 - 13 * 17])
    assert np.count_nonzero(result[:, 123:]) == 2
    assert tuple(transformer.get_feature_names_out()[-27:]) == MATCHUP_INTERACTION_COLUMNS


@pytest.mark.parametrize(
    "x",
    [
        np.zeros((2, 119)),
        np.zeros((2, 241)),
        np.zeros(120),
        np.full((1, 120), np.nan),
        np.full((1, 120), np.inf),
    ],
)
def test_invalid_input_dimensions_or_values(x):
    with pytest.raises(ValueError):
        MatchupInteractionTransformer().fit(x)


def test_fitted_dimension_and_clone():
    transformer = MatchupInteractionTransformer()
    with pytest.raises(NotFittedError):
        transformer.transform(np.zeros((1, 120)))
    transformer.fit(np.zeros((2, 120)))
    with pytest.raises(ValueError, match="dimension"):
        transformer.transform(np.zeros((1, 121)))
    with pytest.raises(ValueError, match="names"):
        transformer.get_feature_names_out(["bad"])
    assert not hasattr(clone(transformer), "n_features_in_")


def test_v2_pipeline_reuses_exact_v1_parameters_and_order():
    v1, v2 = build_v1_pipeline(), build_pipeline()
    assert list(v1.named_steps) == ["imputer", "scaler", "ridge"]
    assert list(v2.named_steps) == ["imputer", "scaler", "matchup", "ridge"]
    for name in v1.named_steps:
        assert joblib.hash(v1.named_steps[name].get_params()) == joblib.hash(
            v2.named_steps[name].get_params()
        )
        assert v1.named_steps[name] is not v2.named_steps[name]
    assert v2.named_steps["ridge"].alpha == 10.0
    assert v2.named_steps["ridge"].solver == "svd"


def test_interactions_use_scaled_not_raw_values():
    x = np.arange(4 * 120, dtype=float).reshape(4, 120) + 10
    x[0, 10] = np.nan
    pipeline = build_pipeline().fit(x, [-3, -1, 1, 3])
    imputed = pipeline.named_steps["imputer"].transform(x)
    scaled = pipeline.named_steps["scaler"].transform(imputed)
    transformed = pipeline[:-1].transform(x)
    np.testing.assert_array_equal(transformed[:, : scaled.shape[1]], scaled)
    expected = np.column_stack(
        [
            scaled[:, a] * scaled[:, b] - scaled[:, c] * scaled[:, d]
            for a, b, c, d in MATCHUP_INDICES
        ]
    )
    np.testing.assert_allclose(transformed[:, -27:], expected)
    assert pipeline.named_steps["ridge"].n_features_in_ == 148
