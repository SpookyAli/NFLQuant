"""CLI for pregame rolling PBP features with strict game-order cutoffs."""

import argparse

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_pregame_pbp import publish_team_game_pregame_pbp_features


def parse_args() -> argparse.Namespace:
    """Parse target seasons and persistence batch size."""

    parser = argparse.ArgumentParser(description="Publish pregame rolling PBP features.")
    parser.add_argument("--seasons", nargs="+", type=int, default=[2018])
    parser.add_argument("--batch-size", type=int, default=500)
    return parser.parse_args()


def main() -> None:
    """Publish and report actual persisted changes."""

    args = parse_args()
    engine = build_engine()
    try:
        result = publish_team_game_pregame_pbp_features(engine, args.seasons, args.batch_size)
    finally:
        engine.dispose()
    print("\nTEAM GAME PREGAME PBP FEATURE PUBLISHER")
    print(f"Feature version:        {result.feature_version}")
    print(f"Source feature version: {result.source_feature_version}")
    print(f"Target games:           {result.target_games}")
    print(f"Feature rows:           {result.feature_rows}")
    print(f"Rows changed:           {result.rows_changed}")


if __name__ == "__main__":
    main()
