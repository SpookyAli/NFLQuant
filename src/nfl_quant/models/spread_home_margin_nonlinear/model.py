"""Change only the final estimator of a fresh frozen V1 pipeline."""

from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.pipeline import Pipeline

from nfl_quant.models.spread_home_margin.model import build_pipeline as build_v1_pipeline
from nfl_quant.models.spread_home_margin_nonlinear.definitions import HGB_PARAMETERS


def build_pipeline() -> Pipeline:
    """Retain independent V1 imputation/scaling and disable early-stopping splits."""
    base = build_v1_pipeline()
    return Pipeline([*base.steps[:-1], ("hgb", HistGradientBoostingRegressor(**HGB_PARAMETERS))])
