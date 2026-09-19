"""V2 matchup ablation with frozen V1 reference and raw-matrix inference."""

from nfl_quant.models.spread_home_margin_v2.artifact import (
    load_artifact,
    predict_home_margins,
    validate_artifact,
)
from nfl_quant.models.spread_home_margin_v2.definitions import (
    MATCHUP_FEATURE_VERSION,
    MATCHUP_INTERACTION_COLUMNS,
    MATCHUP_METRIC_PAIRS,
    SPREAD_HOME_MARGIN_V2_VERSION,
)
from nfl_quant.models.spread_home_margin_v2.runner import (
    run_matchup_from_rows,
    run_spread_home_margin_v2,
)

__all__ = [
    "MATCHUP_FEATURE_VERSION",
    "MATCHUP_INTERACTION_COLUMNS",
    "MATCHUP_METRIC_PAIRS",
    "SPREAD_HOME_MARGIN_V2_VERSION",
    "load_artifact",
    "predict_home_margins",
    "validate_artifact",
    "run_matchup_from_rows",
    "run_spread_home_margin_v2",
]
