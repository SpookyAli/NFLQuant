"""Synchronize Venue Correction V1 canonical venues."""

from dataclasses import asdict
from pprint import pprint

from nfl_quant.core.venues.correction_sync import (
    sync_correction_venues,
)
from nfl_quant.db.engine import build_engine


def main() -> None:
    engine = build_engine()

    try:
        result = sync_correction_venues(
            engine
        )
    finally:
        engine.dispose()

    pprint(
        asdict(result)
    )


if __name__ == "__main__":
    main()