"""Independently validate stored Elo Prospective V1 in a read-only snapshot."""

import argparse
import json

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_elo_prospective.validation import validate_elo_prospective


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    args = parser.parse_args()
    engine = build_engine()
    try:
        report = validate_elo_prospective(engine, args.seasons)
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
        if report["violation_count"]:
            raise SystemExit(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
