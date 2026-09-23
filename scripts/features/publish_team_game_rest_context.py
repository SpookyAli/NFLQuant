"""Publish canonical same-season Rest Context V1 atomically by season."""

import argparse
from dataclasses import asdict

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_rest_context.publisher import publish_rest_context


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    parser.add_argument("--batch-size", type=int, default=1000)
    args = parser.parse_args()
    engine = build_engine()
    try:
        print(asdict(publish_rest_context(engine, args.seasons, batch_size=args.batch_size)))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
