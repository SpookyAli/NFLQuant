"""CLI for NFLverse play-by-play ingestion."""

import argparse

from nfl_quant.db.engine import build_engine
from nfl_quant.ingestion.nflverse.pbp import (
    DEFAULT_BATCH_SIZE,
    ingest_pbp,
)


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments."""

    parser = argparse.ArgumentParser(
        description="Ingest NFLverse play-by-play data."
    )

    parser.add_argument(
        "--seasons",
        nargs="+",
        type=int,
        default=[2018],
        help="NFL seasons to ingest.",
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help="Number of PBP rows per database batch.",
    )

    return parser.parse_args()


def main() -> None:
    """Run NFLverse PBP ingestion."""

    args = parse_args()

    engine = build_engine()

    try:
        result = ingest_pbp(
            engine,
            args.seasons,
            batch_size=args.batch_size,
        )
    finally:
        engine.dispose()

    print("\nNFLVERSE PBP INGESTION")
    print(
        f"Run ID:             {result.ingestion_run_id}"
    )
    print(
        f"Source ID:          {result.source_id}"
    )
    print(
        f"Records extracted:  {result.records_extracted}"
    )
    print(
        f"Records inserted:   {result.records_inserted}"
    )
    print(
        f"Records skipped:    {result.records_skipped}"
    )


if __name__ == "__main__":
    main()