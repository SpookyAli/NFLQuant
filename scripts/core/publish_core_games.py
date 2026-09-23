"""CLI for publishing NFLverse schedule data into Core games."""

import argparse

from nfl_quant.core.games.publisher import (
    publish_core_games,
)
from nfl_quant.db.engine import build_engine


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""

    parser = argparse.ArgumentParser(
        description="Publish NFLverse schedules into canonical Core games."
    )

    parser.add_argument(
        "--seasons",
        nargs="+",
        type=int,
        default=[2018],
        help="NFL seasons to publish.",
    )

    return parser.parse_args()


def main() -> None:
    """Run the Core Game Publisher."""

    args = parse_args()

    engine = build_engine()

    try:
        result = publish_core_games(
            engine,
            args.seasons,
        )
    finally:
        engine.dispose()

    print("\nCORE GAME PUBLISHER")
    print(f"Source ID:        {result.source_id}")
    print(f"Source records:   {result.source_records}")
    print(f"Games synced:     {result.games_synced}")
    print(f"Results synced:   {result.results_synced}")
    print(f"Scheduled games:  {result.scheduled_games}")


if __name__ == "__main__":
    main()