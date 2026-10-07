"""Prepare the frozen weekly champion pipeline; optionally request human-authorized publication."""

import argparse
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.models.spread_home_margin_elo_v1.dataset import normalize_target
from nfl_quant.operations.spread_home_margin_weekly import DEFAULT_EVIDENCE_DIR, run_weekly_champion


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--week", type=int, required=True)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_EVIDENCE_DIR)
    return parser.parse_args()


def main():
    args = parse_args()
    season, week = normalize_target(args.season, args.week)
    engine = build_engine()
    try:
        result = run_weekly_champion(
            engine,
            season,
            week,
            publish=args.publish,
            confirm=input,
            evidence_dir=args.evidence_dir,
        )
        return result.exit_code
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
