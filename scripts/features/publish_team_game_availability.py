"""Publish canonical player and team availability atomically by season."""

import argparse
from dataclasses import asdict

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_availability.publisher import publish_availability


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    parser.add_argument("--batch-size", type=int, default=1000)
    parser.add_argument(
        "--modern-backfill-policy", choices=("reject", "week-aligned"), default="reject"
    )
    args = parser.parse_args()
    engine = build_engine()
    try:
        print(
            asdict(
                publish_availability(
                    engine,
                    args.seasons,
                    batch_size=args.batch_size,
                    modern_backfill_policy=args.modern_backfill_policy,
                )
            )
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
