"""CLI for completed-game team PBP summaries, not pregame predictors."""

import argparse

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_pbp import publish_team_game_pbp_features


def parse_args() -> argparse.Namespace:
    """Parse season selection and persistence batch size."""

    parser = argparse.ArgumentParser(description="Publish completed-game team PBP features.")
    parser.add_argument("--seasons", nargs="+", type=int, default=[2018])
    parser.add_argument("--batch-size", type=int, default=500)
    return parser.parse_args()


def main() -> None:
    """Publish requested seasons and report actual persisted changes."""

    args = parse_args()
    engine = build_engine()
    try:
        result = publish_team_game_pbp_features(engine, args.seasons, args.batch_size)
    finally:
        engine.dispose()
    print("\nTEAM GAME PBP FEATURE PUBLISHER")
    print(f"Feature version:    {result.feature_version}")
    print(f"Games processed:    {result.games_processed}")
    print(f"Feature rows:       {result.feature_rows}")
    print(f"Rows changed:       {result.rows_changed}")


if __name__ == "__main__":
    main()
