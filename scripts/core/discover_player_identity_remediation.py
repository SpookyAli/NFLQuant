"""Read-only local-evidence identity discovery; no operational remediation mode."""

import argparse
import json
import sys
from pathlib import Path

from nfl_quant.core.players.remediation import discover
from nfl_quant.core.players.remediation.contracts import DiscoveryError
from nfl_quant.core.players.synchronization.source import selections_checked
from nfl_quant.db.engine import build_engine


def selection(value):
    try:
        season, run = value.split(":")
        return selections_checked([dict(season=int(season), ingestion_run_id=int(run))])[0]
    except (ValueError, TypeError) as exc:
        raise argparse.ArgumentTypeError("Expected SEASON:INGESTION_RUN_ID") from exc


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source-id", required=True, type=int)
    parser.add_argument("--selection", required=True, action="append", type=selection)
    parser.add_argument("--gsis", required=True, nargs="+")
    parser.add_argument("--evidence-manifest", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.source_id <= 0 or len(set(args.gsis)) != len(args.gsis):
        parser.error("Positive source-id and distinct candidate identifiers required")
    return args


def main():
    args = parse_args()
    engine = None
    try:
        if args.output and args.output.exists():
            raise DiscoveryError("Output already exists; preserved")
        engine = build_engine()
        report = discover(
            engine,
            source_id=args.source_id,
            selections=args.selection,
            candidate_ids=args.gsis,
            evidence_manifest=args.evidence_manifest,
        )
    except DiscoveryError as exc:
        print(f"Discovery failed: {exc.code}", file=sys.stderr)
        return 1
    except Exception:
        print("Discovery failed; no successful report produced", file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()
    rendered = json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    if not args.output:
        print(rendered, end="")
        return 0
    try:
        # Exclusive creation also rejects racing writers, existing symlinks and inputs.
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(rendered)
    except OSError:
        print(
            "Discovery completed; report persistence failed; output not confirmed saved",
            file=sys.stderr,
        )
        return 1
    print(f"Discovery saved: {args.output}")
    print(f"Fingerprint: {report['discovery_fingerprint']}")
    print(f"Counts: {json.dumps(report['counts'], sort_keys=True)}")
    for candidate in report["candidates"]:
        if candidate["blocking_reason_codes"]:
            print(
                f"BLOCK {candidate['pending_gsis_id']}: "
                + ", ".join(candidate["blocking_reason_codes"])
            )
    print("Read-only discovery; no operational authorization")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
