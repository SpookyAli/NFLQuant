"""Bounded local review I/O; exclusive persistence, without operational side effects."""

import json
from pathlib import Path

from .approval_contract import MAX_PLAN_BYTES, MAX_REVIEW_BYTES, ApprovalValidationError, require
from .contracts import DiscoveryError, strict_json


def load_artifact(path, *, kind):
    require(kind in {"plan", "review"})
    limit = MAX_PLAN_BYTES if kind == "plan" else MAX_REVIEW_BYTES
    try:
        with Path(path).open("rb") as handle:
            remaining, chunks = limit + 1, []
            while remaining:
                chunk = handle.read(min(remaining, 1024 * 1024))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            data = b"".join(chunks)
        require(len(data) <= limit, "APPROVAL_INPUT_LIMIT")
        return strict_json(data)
    except (OSError, DiscoveryError, RecursionError) as exc:
        raise ApprovalValidationError("APPROVAL_INPUT_INVALID") from exc


def save_artifact(path, value):
    try:
        rendered = json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"
        require(len(rendered.encode("utf-8")) <= MAX_REVIEW_BYTES, "APPROVAL_OUTPUT_LIMIT")
        with Path(path).open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered)
    except ApprovalValidationError:
        raise
    except (OSError, ValueError) as exc:
        raise ApprovalValidationError("APPROVAL_OUTPUT_NOT_SAVED") from exc
