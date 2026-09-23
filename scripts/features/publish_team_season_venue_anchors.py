"""Publish canonical team-season Venue Anchor V1."""

import argparse
from dataclasses import asdict

from nfl_quant.core.venues.anchor_publisher import (
    publish_team_season_venue_anchors,
)
from nfl_quant.db.engine import build_engine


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

    args = parser.parse_args()

    engine = build_engine()

    try:
        result = (
            publish_team_season_venue_anchors(
                engine,
                args.seasons,
            )
        )
    finally:
        engine.dispose()

    print(asdict(result))


if __name__ == "__main__":
    main()