"""Publish versioned depth-chart QB1 context, not confirmed game starters."""

import argparse
from dataclasses import asdict

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_qb_context.publisher import publish_qb_context


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    args = parser.parse_args()
    engine = build_engine()
    try:
        print(asdict(publish_qb_context(engine, args.seasons)))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
