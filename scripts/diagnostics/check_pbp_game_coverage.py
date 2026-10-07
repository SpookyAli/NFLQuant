"""Validate persisted NFLverse PBP coverage against canonical Core games."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from nfl_quant.db.engine import build_engine
from nfl_quant.diagnostics.pbp_game_coverage import print_report, validate_pbp_game_coverage


def parse_args(
    argv: Sequence[str] | None = None,
) -> argparse.Namespace:
    """Parse season selection."""

    parser = argparse.ArgumentParser(
        description=("Validate persisted NFLverse PBP coverage against canonical Core games."),
    )

    parser.add_argument(
        "--seasons",
        nargs="+",
        type=int,
        required=True,
        help="NFL seasons to validate.",
    )

    return parser.parse_args(argv)


def main() -> None:
    """Validate persisted PBP identity and canonical-game coverage."""
    args = parse_args()
    engine = build_engine()
    try:
        report = validate_pbp_game_coverage(engine, args.seasons)
    finally:
        engine.dispose()
    print_report(report)
    if report.violation_count:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
