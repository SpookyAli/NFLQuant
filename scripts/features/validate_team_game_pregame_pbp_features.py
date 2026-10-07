"""Read-only validation of target grain and strict pregame history provenance."""

import argparse

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_pregame_pbp.validation import validate_pregame_pbp


def main() -> None:
    """Compare independent SQL history sets against stored rows, without writes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, default=[2018])
    args = parser.parse_args()
    engine = build_engine()
    try:
        report = validate_pregame_pbp(engine, args.seasons)
        for season in report.seasons:
            print(f"Season {season.season}: {season.violation_count} invariant violations")
            print(f"Feature rows: {season.feature_rows}")
            print(f"MAX(updated_at): {season.max_updated_at}")
            for violation in season.violations[:20]:
                print(dict(violation))
    finally:
        engine.dispose()
    if report.violation_count:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
