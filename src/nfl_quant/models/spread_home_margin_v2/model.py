"""V2 changes only representation while preserving frozen V1 preprocessing and Ridge."""

from sklearn.pipeline import Pipeline

from nfl_quant.models.spread_home_margin.model import build_pipeline as build_v1_pipeline
from nfl_quant.models.spread_home_margin_v2.matchup import MatchupInteractionTransformer


def build_pipeline() -> Pipeline:
    """Create fresh V1 stages with the interaction transformer inserted after scaling."""

    base = build_v1_pipeline()
    return Pipeline(
        [*base.steps[:-1], ("matchup", MatchupInteractionTransformer()), base.steps[-1]]
    )
