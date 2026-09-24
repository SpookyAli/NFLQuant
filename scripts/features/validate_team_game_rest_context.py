"""Independently validate Rest Context read-only, optionally against a prior report."""

import argparse
import json
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_rest_context.validation import validate_rest_context


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    baseline = json.loads(args.baseline.read_text(encoding="utf-8-sig")) if args.baseline else None
    engine = build_engine()
    try:
        reports = validate_rest_context(engine, args.seasons, baseline=baseline)
        print(json.dumps(reports, indent=2, default=str))
        if any(r["violations"] for r in reports.values()):
            raise SystemExit(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
