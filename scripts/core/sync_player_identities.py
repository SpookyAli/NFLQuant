"""Default read-only identity preflight; --apply requires an exact plan and approvals."""

import argparse
import json
from pathlib import Path

from nfl_quant.core.players.synchronization import apply_plan, preflight
from nfl_quant.core.players.synchronization.source import selections_checked
from nfl_quant.db.engine import build_engine


def selection(value):
    try:
        season, run = value.split(":")
        return selections_checked([dict(season=int(season), ingestion_run_id=int(run))])[0]
    except (ValueError, TypeError) as exc:
        raise argparse.ArgumentTypeError("Expected SEASON:INGESTION_RUN_ID") from exc


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-id", required=True, type=int)
    parser.add_argument("--selection", required=True, action="append", type=selection)
    parser.add_argument("--gsis", nargs="+", help="Optional explicit smaller candidate batch")
    parser.add_argument("--output", type=Path, help="Local plan or apply report JSON")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--approval", type=Path)
    args = parser.parse_args()
    if args.source_id <= 0:
        parser.error("source-id must be positive")
    if args.apply != (args.plan is not None and args.approval is not None):
        parser.error("--apply requires --plan and --approval; neither is allowed in preflight")
    if not args.apply and (args.plan is not None or args.approval is not None):
        parser.error("Plan/approval files are apply-only inputs")
    return args


def read_json(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def print_summary(result, output, saved=True):
    applying = "transaction_committed" in result
    counts = result["reconciliation"] if applying else result["counts"]
    print("PLAYER IDENTITY SYNCHRONIZATION")
    print(f"Output {'saved' if saved else 'NOT saved'}: {output}")
    print(f"Plan fingerprint: {result['plan_fingerprint']}")
    for scope in result["selections"]:
        print(f"Snapshot: season {scope['season']} / run {scope['ingestion_run_id']}")
    print(f"Source rows: {counts['source_rows']}")
    print(f"Anonymous rows: {counts['anonymous_rows']}")
    print(f"Candidates: {len(result['outcomes']) if applying else len(result['candidates'])}")
    blocked = (
        result["blocked"]
        if applying
        else sum(c["proposed_action"] == "BLOCK" for c in result["candidates"])
    )
    print(f"Blocked candidates: {blocked}")
    if applying:
        print(f"Transaction committed: {result['transaction_committed']}")
        print(f"New canonical players: {result['new_canonical_players']}")
        print(f"New GSIS links: {result['new_gsis_links']}")
    else:
        print(f"Integrity diagnostics: {len(result['diagnostics'])}")
        print("Transaction outcome: read-only preflight; no identity writes")


def main():
    args = parse_args()
    engine = None
    try:
        selections = selections_checked(args.selection)
        if args.apply:
            plan, approval = read_json(args.plan), read_json(args.approval)
            if (
                plan["source_id"] != args.source_id
                or plan["selections"] != selections
                or plan["candidate_filter"] != (sorted(args.gsis) if args.gsis else None)
            ):
                raise ValueError("CLI scope must exactly match approved plan")
        engine = build_engine()
        if args.apply:
            result = apply_plan(engine, plan, approval)
        else:
            result = preflight(
                engine, source_id=args.source_id, selections=selections, candidate_ids=args.gsis
            )
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(
            f"Identity synchronization failed ({type(exc).__name__}); no successful apply reported"
        )
        return 1
    except Exception:
        print(
            "Identity synchronization database/application failure; verify audit state before retry"
        )
        return 1
    finally:
        if engine is not None:
            engine.dispose()
    rendered = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        try:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered, encoding="utf-8")
        except OSError:
            print_summary(result, args.output, saved=False)
            print(
                "Local report write failed; database outcome above is unchanged. "
                "Do not infer rollback."
            )
            return 1
        print_summary(result, args.output)
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
