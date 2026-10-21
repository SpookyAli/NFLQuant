"""Publish trusted Champion outputs with generation-owned timestamps; no overrides."""

import argparse
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.predictions.prospective_ledger.publisher import (
    PublicationConflictError,
    publish_batch,
)
from nfl_quant.predictions.prospective_ledger.spread_home_margin_champion_adapter import (
    load_predictions,
)
from nfl_quant.predictions.prospective_ledger.validation import PredictionValidationError


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("predictions", "manifest", "artifact"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        records = load_predictions(args.predictions, args.manifest, args.artifact)
        engine = build_engine()
        try:
            result = publish_batch(engine, records)
        finally:
            engine.dispose()
    except PublicationConflictError as exc:
        print(str(exc))
        for outcome in exc.result.outcomes:
            if outcome.differing_fields:
                print(f"Conflict: {outcome.publication_key}: {', '.join(outcome.differing_fields)}")
        return 1
    except PredictionValidationError as exc:
        print(str(exc))
        return 1
    print("CHAMPION PROSPECTIVE LEDGER ADAPTER V1")
    for name in ("attempted", "inserted", "already_published", "conflicts"):
        print(f"{name}: {getattr(result, name)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
