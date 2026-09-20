"""Validate availability read-only; optionally compare a prior JSON validation report."""

import argparse
import json
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_availability.validation import validate_availability


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    parser.add_argument(
        "--modern-backfill-policy", choices=("reject", "week-aligned"), default="reject"
    )
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    baseline = json.loads(args.baseline.read_text(encoding="utf-8-sig")) if args.baseline else None
    engine = build_engine()
    try:
        reports = validate_availability(
            engine,
            args.seasons,
            modern_backfill_policy=args.modern_backfill_policy,
            baseline=baseline,
        )
        print(json.dumps(reports, indent=2, default=str))
        if any(r["violations"] for r in reports.values()):
            raise SystemExit(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
