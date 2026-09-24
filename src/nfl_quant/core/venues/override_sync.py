"""Game Venue Override V1 synchronization."""

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.engine import Engine

from nfl_quant.core.venues.override_reference_v1 import (
    GAME_VENUE_OVERRIDES,
    validate_override_reference_contract,
)
from nfl_quant.core.venues.override_repository import (
    synchronize_game_venue_overrides,
)


@dataclass(frozen=True, slots=True)
class GameVenueOverrideSyncResult:
    overrides: int
    rows_changed: int


def sync_game_venue_overrides(
    engine: Engine,
) -> GameVenueOverrideSyncResult:
    """Synchronize frozen Venue Correction V1 overrides."""

    validate_override_reference_contract()

    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT pg_advisory_xact_lock("
                "684221707"
                ")"
            )
        )

        (
            overrides,
            rows_changed,
        ) = synchronize_game_venue_overrides(
            connection,
            overrides=GAME_VENUE_OVERRIDES,
        )

    return GameVenueOverrideSyncResult(
        overrides=overrides,
        rows_changed=rows_changed,
    )