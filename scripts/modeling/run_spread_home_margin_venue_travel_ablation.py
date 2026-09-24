"""Run the pre-registered Venue & Travel Context V1 paired spread experiment."""

import argparse
import json
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.models.spread_home_margin_venue_travel_ablation.definitions import (
    DEFAULT_OUTPUT_DIR,
)
from nfl_quant.models.spread_home_margin_venue_travel_ablation.runner import (
    run_ablation,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
    )

    args = parser.parse_args()

    engine = build_engine()

    try:
        result = run_ablation(
            engine,
            output_dir=args.output_dir,
        )

        print(
            json.dumps(
                result["metrics"],
                indent=2,
                sort_keys=True,
            )
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()