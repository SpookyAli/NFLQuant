"""Synchronize canonical Venue Reference V1."""

from dataclasses import asdict
from pprint import pprint

from nfl_quant.core.venues.sync import (
    sync_core_venues,
)
from nfl_quant.db.engine import build_engine


def main() -> None:
    engine = build_engine()

    try:
        result = sync_core_venues(
            engine
        )
    finally:
        engine.dispose()

    pprint(asdict(result))


if __name__ == "__main__":
    main()