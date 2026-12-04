"""Bounded local JSON I/O, separate from pure offline planning."""

import json
from pathlib import Path

from .contracts import DiscoveryError, strict_json
from .plan_contract import MAX_INPUT_BYTES, PlanValidationError, check


def load_discovery(path):
    try:
        with Path(path).open("rb") as handle:
            data = handle.read(MAX_INPUT_BYTES + 1)
        check(len(data) <= MAX_INPUT_BYTES, "PLANNER_INPUT_LIMIT")
        return strict_json(data)
    except (OSError, DiscoveryError, RecursionError) as exc:
        raise PlanValidationError("PLANNER_INPUT_INVALID") from exc


def save_plan(path, plan):
    """Exclusive creation preserves inputs, existing outputs, symlinks and racing files."""
    try:
        rendered = json.dumps(plan, sort_keys=True, indent=2, allow_nan=False) + "\n"
        with Path(path).open("x", encoding="utf-8") as handle:
            handle.write(rendered)
    except (OSError, ValueError) as exc:
        raise PlanValidationError("PLANNER_OUTPUT_NOT_SAVED") from exc
