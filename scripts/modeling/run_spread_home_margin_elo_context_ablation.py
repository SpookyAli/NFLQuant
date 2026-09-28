"""Run the frozen primary Elo context ablation from one read-only database snapshot."""

import argparse
import json
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.models.spread_home_margin_elo_context_ablation.definitions import DEFAULT_OUTPUT_DIR
from nfl_quant.models.spread_home_margin_elo_context_ablation.runner import run_ablation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    engine = build_engine()
    try:
        result = run_ablation(engine, output_dir=args.output_dir)
        print(json.dumps(result["metrics"], indent=2, sort_keys=True, allow_nan=False))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
