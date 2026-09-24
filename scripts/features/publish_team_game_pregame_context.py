"""Publish integrated Team Game Pregame Context V1."""

import argparse

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_pregame_context.definitions import VERSION
from nfl_quant.features.team_game_pregame_context.publisher import publish_pregame_context


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, default=[2018])
    parser.add_argument("--batch-size", type=int, default=1000)
    return parser.parse_args()


def main():
    args = parse_args()
    engine = build_engine()
    try:
        result = publish_pregame_context(engine, args.seasons, batch_size=args.batch_size)
        print(f"Feature version: {VERSION}")
        print(f"Seasons processed: {list(result.seasons)}")
        print(f"Target games: {result.target_games}")
        print(f"Team rows: {result.team_rows}")
        print(f"Rows changed: {result.rows_changed}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
