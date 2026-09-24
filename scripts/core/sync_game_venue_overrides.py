"""Synchronize Game Venue Override V1."""

from dataclasses import asdict
from pprint import pprint

from nfl_quant.core.venues.override_sync import (
    sync_game_venue_overrides,
)
from nfl_quant.db.engine import build_engine


def main() -> None:
    engine = build_engine()

    try:
        result = sync_game_venue_overrides(
            engine
        )
    finally:
        engine.dispose()

    pprint(
        asdict(result)
    )


if __name__ == "__main__":
    main()