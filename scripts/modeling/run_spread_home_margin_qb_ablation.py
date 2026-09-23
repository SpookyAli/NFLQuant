"""Run paired 120/132-feature Ridge ablation; no promotion, tuning, or final model."""

import argparse
import json
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.models.spread_home_margin.definitions import DEFAULT_SEASONS
from nfl_quant.models.spread_home_margin_qb_ablation.definitions import DEFAULT_OUTPUT_DIR
from nfl_quant.models.spread_home_margin_qb_ablation.runner import run_ablation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, default=list(DEFAULT_SEASONS))
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    engine = build_engine()
    try:
        metrics, _ = run_ablation(engine, args.seasons, output_dir=args.output_dir)
    finally:
        engine.dispose()
    print(json.dumps(metrics, indent=2))
    for name in ("metrics.json", "walk_forward_predictions.csv", "manifest.json"):
        print(args.output_dir / name)


if __name__ == "__main__":
    main()
