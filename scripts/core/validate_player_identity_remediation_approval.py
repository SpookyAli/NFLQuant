"""Seal explicit offline reviews or validate sealed reviews; no operational authorization."""

import argparse
import sys
from pathlib import Path

from nfl_quant.core.players.remediation.approval import seal_approval
from nfl_quant.core.players.remediation.approval_contract import ApprovalValidationError
from nfl_quant.core.players.remediation.approval_io import load_artifact, save_artifact
from nfl_quant.core.players.remediation.approval_validation import validate_approval


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, input_name in (("seal", "manifest"), ("validate", "approval")):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("--plan", required=True, type=Path)
        command.add_argument("--" + input_name, required=True, type=Path)
        command.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        review_path = args.manifest if args.command == "seal" else args.approval
        if args.output.exists() or args.output.resolve() in {
            args.plan.resolve(),
            review_path.resolve(),
        }:
            raise ApprovalValidationError("APPROVAL_OUTPUT_ALREADY_EXISTS")
        plan = load_artifact(args.plan, kind="plan")
        review = load_artifact(review_path, kind="review")
        if args.command == "seal":
            artifact = seal_approval(plan, review)
            report = validate_approval(plan, artifact)
        else:
            artifact = report = validate_approval(plan, review)
        save_artifact(args.output, artifact)
    except ApprovalValidationError as exc:
        print(f"Offline review failed: {exc.code}; delivery not confirmed", file=sys.stderr)
        return 1
    except Exception:
        print("Offline review failed; delivery not confirmed", file=sys.stderr)
        return 1
    print(f"Offline review artifact saved: {args.output}")
    print(f"Approval fingerprint: {report['approval_fingerprint']}")
    print(
        "Valid review data; "
        f"complete_batch_review_eligible={report['complete_batch_review_eligible']}"
    )
    print("Operator authentication not established; no operational authorization")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
