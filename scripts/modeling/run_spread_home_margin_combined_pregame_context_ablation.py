"""Run the frozen combined pregame context ablation without database writes."""

import argparse
import json
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation.definitions import (
    DEFAULT_OUTPUT_DIR,
)
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation.runner import (
    run_ablation,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort", choices=("primary", "sensitivity", "all"), default="all")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    engine = build_engine()
    try:
        results = run_ablation(engine, cohort=args.cohort, output_dir=args.output_dir)
        print(
            json.dumps(
                {
                    name: {
                        field: result["metrics"][field]
                        for field in (
                            "aggregate_oof",
                            "promotion_assessment",
                        )
                    }
                    for name, result in results.items()
                },
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
