"""Check the frozen champion's target-week readiness without running inference."""

import argparse
from dataclasses import fields

from nfl_quant.db.engine import build_engine
from nfl_quant.models.spread_home_margin_champion.readiness import validate_readiness
from nfl_quant.models.spread_home_margin_elo_v1.dataset import normalize_target


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--week", type=int, required=True)
    return parser.parse_args()


def main():
    args = parse_args()
    season, week = normalize_target(args.season, args.week)
    engine = build_engine()
    try:
        report = validate_readiness(engine, season, week)
    except ValueError as exc:
        print(f"READINESS: FAIL\n{exc}")
        return 1
    finally:
        engine.dispose()
    print("SPREAD HOME MARGIN CHAMPION READINESS")
    for field in fields(report):
        if field.name != "violations":
            value = getattr(report, field.name)
            if field.name == "cutoff_at" and value is not None:
                value = value.isoformat()
            print(f"{field.name.replace('_', ' ').capitalize()}: {value}")
    print(f"Violation count: {report.violation_count}")
    print(f"READINESS: {'PASS' if report.ready else 'FAIL'}")
    for violation in report.violations:
        print(violation)
    return 0 if report.ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
