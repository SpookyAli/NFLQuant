"""Explicit champion and operator rollback identities."""

from nfl_quant.models.spread_home_margin import definitions as ridge
from nfl_quant.models.spread_home_margin_elo_v1 import definitions as elo

CHAMPION_CONTRACT_VERSION = "spread_home_margin_champion_v1"
ACTIVE_MODEL_VERSION = "spread_home_margin_ridge_elo_v1"
ROLLBACK_MODEL_VERSION = "spread_home_margin_ridge_v1"


def validate_contract():
    """Fail closed before dispatch if either model package identity drifts."""
    if ACTIVE_MODEL_VERSION == ROLLBACK_MODEL_VERSION:
        raise ValueError("Active and rollback model identities must differ")
    if elo.MODEL_VERSION != ACTIVE_MODEL_VERSION:
        raise ValueError("Active model package identity drift")
    if ridge.SPREAD_HOME_MARGIN_BASELINE_VERSION != ROLLBACK_MODEL_VERSION:
        raise ValueError("Rollback model package identity drift")
