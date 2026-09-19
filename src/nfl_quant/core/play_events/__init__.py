"""Canonical current-state NFL play events."""

from nfl_quant.core.play_events.publisher import (
    PlayEventPublicationResult,
    publish_core_play_events,
)

__all__ = ["PlayEventPublicationResult", "publish_core_play_events"]
