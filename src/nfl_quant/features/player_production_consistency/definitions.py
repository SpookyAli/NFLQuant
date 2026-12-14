"""PA-03 output schema using PA-02's statistical variables and window definitions."""

from nfl_quant.features.player_pregame_rolling.definitions import (
    AVERAGE_METRICS,
    WINDOW_SIZES,
)
from nfl_quant.features.player_pregame_rolling.definitions import (
    FEATURE_FIELDS as ROLLING_FEATURE_FIELDS,
)

PLAYER_PRODUCTION_CONSISTENCY_VERSION = "player_production_consistency_v1"
METADATA_FIELDS = ROLLING_FEATURE_FIELDS[:9]
CONSISTENCY_METRICS = (
    "median",
    "min",
    "max",
    "variance",
    "stddev",
    "q1",
    "q3",
    "iqr",
    "mad",
    "zero_rate",
    "cv",
)
FEATURE_FIELDS = (
    *METADATA_FIELDS,
    *(
        field
        for window in WINDOW_SIZES
        for field in (
            f"{window}_games",
            *(
                f"{window}_{metric}_{statistic}"
                for metric in CONSISTENCY_METRICS
                for statistic in AVERAGE_METRICS
            ),
        )
    ),
)
