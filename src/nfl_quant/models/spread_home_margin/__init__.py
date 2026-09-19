"""Home scoring-margin baseline: evaluation, trusted artifacts, and label-free inference."""

from nfl_quant.models.spread_home_margin.artifact import load_artifact, predict_home_margins
from nfl_quant.models.spread_home_margin.definitions import (
    RIDGE_ALPHA,
    SPREAD_HOME_MARGIN_BASELINE_VERSION,
    SPREAD_TARGET,
)
from nfl_quant.models.spread_home_margin.runner import (
    run_baseline_from_rows,
    run_spread_home_margin_baseline,
)

__all__ = [
    "RIDGE_ALPHA",
    "SPREAD_HOME_MARGIN_BASELINE_VERSION",
    "SPREAD_TARGET",
    "load_artifact",
    "predict_home_margins",
    "run_baseline_from_rows",
    "run_spread_home_margin_baseline",
]
