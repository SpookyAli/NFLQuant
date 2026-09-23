"""Publish Matrix V2 beside frozen V1 with season-atomic source validation."""

import argparse
from dataclasses import asdict

from nfl_quant.db.engine import build_engine
from nfl_quant.models.game_feature_matrix_v2.publisher import publish_game_model_matrix_v2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    parser.add_argument("--batch-size", type=int, default=500)
    args = parser.parse_args()
    engine = build_engine()
    try:
        print(asdict(publish_game_model_matrix_v2(engine, args.seasons, args.batch_size)))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
