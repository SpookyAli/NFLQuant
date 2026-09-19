"""Append only the explicit standardized football matchup products."""

import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.utils.validation import check_array, check_is_fitted

from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.spread_home_margin_v2.definitions import (
    MATCHUP_INDICES,
    MATCHUP_INTERACTION_COLUMNS,
)


class MatchupInteractionTransformer(TransformerMixin, BaseEstimator):
    """Preserve scaled inputs/indicators and append Hoff*Adef - Aoff*Hdef.

    Fit records dimensions only. No means, scales, or other statistics are learned.
    Original predictors occupy the first 120 positions regardless of indicator count.
    """

    def fit(self, X, y=None):
        """Validate the scaled input and record its width, without inspecting labels."""

        X = check_array(X, dtype=np.float64)
        raw_count = len(MODEL_FEATURE_COLUMNS)
        if not raw_count <= X.shape[1] <= 2 * raw_count:
            raise ValueError(
                "Expected original predictors followed by optional missing indicators."
            )
        self.n_features_in_ = X.shape[1]
        self.interaction_columns_ = MATCHUP_INTERACTION_COLUMNS
        return self

    def transform(self, X):
        """Compute deterministic products using the training-fitted upstream scaler output."""

        check_is_fitted(self, ["n_features_in_", "interaction_columns_"])
        X = check_array(X, dtype=np.float64)
        if X.shape[1] != self.n_features_in_:
            raise ValueError("Scaled feature dimension differs from the fitted matchup contract.")
        indices = np.asarray(MATCHUP_INDICES)
        with np.errstate(over="ignore", invalid="ignore"):
            interactions = X[:, indices[:, 0]] * X[:, indices[:, 1]] - (
                X[:, indices[:, 2]] * X[:, indices[:, 3]]
            )
        if not np.all(np.isfinite(interactions)):
            raise ValueError(
                "Matchup interactions overflowed; expected finite standardized inputs."
            )
        return np.column_stack((X, interactions))

    def get_feature_names_out(self, input_features=None):
        """Expose deterministic output names, preserving supplied upstream indicator names."""

        check_is_fitted(self, ["n_features_in_", "interaction_columns_"])
        if input_features is None:
            input_features = [
                *MODEL_FEATURE_COLUMNS,
                *(
                    f"missing_indicator_{index}"
                    for index in range(self.n_features_in_ - len(MODEL_FEATURE_COLUMNS))
                ),
            ]
        if len(input_features) != self.n_features_in_:
            raise ValueError("Input feature names do not match the fitted width.")
        return np.asarray([*input_features, *MATCHUP_INTERACTION_COLUMNS], dtype=object)
