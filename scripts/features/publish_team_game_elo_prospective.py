"""Publish Elo Prospective V1 in one validated transaction for all requested seasons."""

import argparse

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_elo_prospective.definitions import VERSION
from nfl_quant.features.team_game_elo_prospective.publisher import publish_elo_prospective


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    parser.add_argument("--batch-size", type=int, default=1000)
    args = parser.parse_args()
    engine = build_engine()
    try:
        result = publish_elo_prospective(engine, args.seasons, batch_size=args.batch_size)
        print(f"Feature version: {VERSION}")
        print(f"Requested seasons: {list(result.seasons)}")
        print(f"Covered seasons: {list(result.covered_seasons)}")
        print(f"Target games: {result.target_games}")
        print(f"Team rows: {result.team_rows}")
        print(f"Rows changed: {result.rows_changed}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
