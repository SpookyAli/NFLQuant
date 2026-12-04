"""Generate an offline discovery-bound identity proposal; no database or apply mode."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from nfl_quant.core.players.remediation.plan_contract import PlanValidationError
from nfl_quant.core.players.remediation.plan_io import load_discovery, save_plan
from nfl_quant.core.players.remediation.plan_validation import validate_plan
from nfl_quant.core.players.remediation.planner import build_plan


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--discovery", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.discovery.resolve() == args.output.resolve() or args.output.exists():
            raise PlanValidationError("PLANNER_OUTPUT_ALREADY_EXISTS")
        discovery = load_discovery(args.discovery)
        plan = build_plan(discovery, created_at=datetime.now(UTC).isoformat())
        validate_plan(plan, discovery)
        save_plan(args.output, plan)
    except PlanValidationError as exc:
        print(f"Planning failed: {exc.code}; delivery not confirmed", file=sys.stderr)
        return 1
    except Exception:
        print("Planning failed; delivery not confirmed", file=sys.stderr)
        return 1
    print(f"Offline plan saved: {args.output}")
    print(f"Fingerprint: {plan['plan_fingerprint']}")
    print(f"Actions: {json.dumps(plan['counts']['actions'], sort_keys=True)}")
    print("Operator review required; no operational authorization")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
