"""Pinned preflight and individually approved synchronization; never automatic onboarding."""

from nfl_quant.core.players.synchronization.service import apply_plan, preflight

__all__ = ["apply_plan", "preflight"]
