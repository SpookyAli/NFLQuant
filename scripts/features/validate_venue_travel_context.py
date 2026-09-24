"""Independently validate Venue & Travel Context V1."""

import argparse
import json
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.features.venue_travel_context.validation import (
    validate_venue_travel_context,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "--seasons",
        nargs="+",
        type=int,
        required=True,
    )

    parser.add_argument(
        "--baseline",
        type=Path,
    )

    parser.add_argument(
        "--write-baseline",
        type=Path,
    )

    args = parser.parse_args()

    baseline = None

    if args.baseline is not None:
        baseline = json.loads(
            args.baseline.read_text(
                encoding="utf-8-sig"
            )
        )

    engine = build_engine()

    try:
        reports = (
            validate_venue_travel_context(
                engine,
                args.seasons,
                baseline=baseline,
            )
        )
    finally:
        engine.dispose()

    if args.write_baseline is not None:
        args.write_baseline.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        args.write_baseline.write_text(
            json.dumps(
                reports,
                indent=2,
                default=str,
                sort_keys=True,
            ),
            encoding="utf-8",
        )

    console_reports = {
        season: {
            key: value
            for key, value in report.items()
            if key != "snapshot"
        }
        for season, report in reports.items()
    }

    print(
        json.dumps(
            console_reports,
            indent=2,
            default=str,
            sort_keys=True,
        )
    )

    if any(
        report["violations"]
        for report in reports.values()
    ):
        raise SystemExit(
            1
        )


if __name__ == "__main__":
    main()