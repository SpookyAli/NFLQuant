"""Publish Game Venue Context V1 and Team Game Travel Context V1."""

import argparse
from dataclasses import asdict

from nfl_quant.db.engine import build_engine
from nfl_quant.features.venue_travel_context.publisher import (
    publish_venue_travel_context,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "--seasons",
        nargs="+",
        type=int,
        required=True,
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
    )

    args = parser.parse_args()

    engine = build_engine()

    try:
        result = publish_venue_travel_context(
            engine,
            args.seasons,
            batch_size=args.batch_size,
        )
    finally:
        engine.dispose()

    print(
        asdict(
            result
        )
    )


if __name__ == "__main__":
    main()