"""CLI for publishing NFLverse raw PBP into canonical Core play events."""

import argparse

from nfl_quant.core.play_events import publish_core_play_events
from nfl_quant.db.engine import build_engine


def parse_args() -> argparse.Namespace:
    """Parse season selection and database batch size."""

    parser = argparse.ArgumentParser(description="Publish canonical Core play events.")
    parser.add_argument("--seasons", nargs="+", type=int, default=[2018])
    parser.add_argument("--batch-size", type=int, default=1000)
    return parser.parse_args()


def main() -> None:
    """Run the publisher and report actual changes."""

    args = parse_args()
    engine = build_engine()
    try:
        result = publish_core_play_events(engine, args.seasons, args.batch_size)
    finally:
        engine.dispose()

    print("\nCORE PLAY EVENT PUBLISHER")
    print(f"Source ID:             {result.source_id}")
    print(f"Source records:        {result.source_records}")
    print(f"Events changed:        {result.events_changed}")
    print(f"External IDs changed:  {result.external_ids_changed}")


if __name__ == "__main__":
    main()
