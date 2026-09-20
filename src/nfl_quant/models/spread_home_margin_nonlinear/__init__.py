"""Controlled nonlinear Home Margin candidate, with frozen V1 as champion."""

from nfl_quant.models.spread_home_margin_nonlinear.artifact import (
    load_artifact,
    predict_home_margins,
    validate_artifact,
)
from nfl_quant.models.spread_home_margin_nonlinear.definitions import (
    HGB_PARAMETERS,
    SPREAD_HOME_MARGIN_NONLINEAR_VERSION,
)
from nfl_quant.models.spread_home_margin_nonlinear.runner import (
    run_nonlinear_from_rows,
    run_spread_home_margin_nonlinear,
)

__all__ = [
    "HGB_PARAMETERS",
    "SPREAD_HOME_MARGIN_NONLINEAR_VERSION",
    "load_artifact",
    "predict_home_margins",
    "validate_artifact",
    "run_nonlinear_from_rows",
    "run_spread_home_margin_nonlinear",
]
