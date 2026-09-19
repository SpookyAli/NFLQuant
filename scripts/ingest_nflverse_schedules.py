"""CLI for NFLverse schedule ingestion."""

import argparse

from nfl_quant.db.engine import build_engine
from nfl_quant.ingestion.nflverse.schedules import (
    ingest_schedules,
)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""

    parser = argparse.ArgumentParser(
        description="Ingest NFLverse schedules."
    )

    parser.add_argument(
        "--seasons",
        nargs="+",
        type=int,
        default=[2018],
        help="NFL seasons to ingest.",
    )

    return parser.parse_args()


def main() -> None:
    """Run NFLverse schedule ingestion."""

    args = parse_args()

    engine = build_engine()

    try:
        result = ingest_schedules(
            engine,
            args.seasons,
        )
    finally:
        engine.dispose()

    print("\nNFLVERSE SCHEDULE INGESTION")
    print(f"Run ID:     {result.ingestion_run_id}")
    print(f"Source ID:  {result.source_id}")
    print(f"Extracted:  {result.records_extracted}")
    print(f"Inserted:   {result.records_inserted}")
    print(f"Skipped:    {result.records_skipped}")


if __name__ == "__main__":
    main()