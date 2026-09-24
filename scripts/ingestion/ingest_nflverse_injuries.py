"""Ingest immutable nflverse injury versions, one source partition at a time."""

import argparse
from dataclasses import asdict

from nfl_quant.db.engine import build_engine
from nfl_quant.ingestion.nflverse.injuries import ingest_injuries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    parser.add_argument("--batch-size", type=int, default=1000)
    args = parser.parse_args()
    engine = build_engine()
    try:
        print(asdict(ingest_injuries(engine, args.seasons, batch_size=args.batch_size)))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
