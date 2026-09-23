"""CLI for the shared game-level model feature matrix."""

import argparse

from nfl_quant.db.engine import build_engine
from nfl_quant.models.game_feature_matrix import publish_game_model_matrix


def parse_args() -> argparse.Namespace:
    """Parse target seasons and requested write batch size."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, default=[2018])
    parser.add_argument("--batch-size", type=int, default=500)
    return parser.parse_args()


def main() -> None:
    """Publish without training a model or consuming market prices."""

    args = parse_args()
    engine = build_engine()
    try:
        result = publish_game_model_matrix(engine, args.seasons, args.batch_size)
    finally:
        engine.dispose()
    print("\nGAME MODEL FEATURE MATRIX PUBLISHER")
    print(f"Matrix version:         {result.matrix_version}")
    print(f"Source feature version: {result.source_feature_version}")
    print(f"Target games:           {result.target_games}")
    print(f"Matrix rows:            {result.matrix_rows}")
    print(f"Labeled rows:           {result.labeled_rows}")
    print(f"Unlabeled rows:         {result.unlabeled_rows}")
    print(f"Rows changed:           {result.rows_changed}")


if __name__ == "__main__":
    main()
