"""Read-only independent Team Game Pregame Context V1 validation."""

import argparse
import json

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_pregame_context.validation import validate_pregame_context


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, default=[2018])
    return parser.parse_args()


def main():
    args = parse_args()
    engine = build_engine()
    try:
        report = validate_pregame_context(engine, args.seasons)
        print(json.dumps(report, indent=2, default=str))
        if report["violation_count"]:
            raise SystemExit(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
