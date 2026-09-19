"""A fresh, deterministic median-imputation/scaling/Ridge pipeline per fit."""

from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from nfl_quant.models.spread_home_margin.definitions import RIDGE_ALPHA


def build_pipeline() -> Pipeline:
    """Fit all preprocessing inside the caller's training fold, never globally."""

    return Pipeline(
        [
            (
                "imputer",
                SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True),
            ),
            ("scaler", StandardScaler()),
            ("ridge", Ridge(alpha=RIDGE_ALPHA, solver="svd")),
        ]
    )
