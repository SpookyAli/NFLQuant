"""Ingest separate weekly/snapshot depth-chart partitions and resolve player IDs."""

import argparse
from dataclasses import asdict

from nfl_quant.db.engine import build_engine
from nfl_quant.ingestion.nflverse.depth_charts import ingest_depth_charts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    args = parser.parse_args()
    engine = build_engine()
    try:
        print(asdict(ingest_depth_charts(engine, args.seasons)))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
