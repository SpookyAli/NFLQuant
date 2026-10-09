"""Publish trusted V2 prospective outputs atomically into the immutable ledger."""

import argparse
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.predictions.prospective_ledger.publisher import (
    PublicationConflictError,
    publish_batch,
)
from nfl_quant.predictions.prospective_ledger.spread_home_margin_v2_adapter import (
    load_predictions,
    parse_timestamp,
)
from nfl_quant.predictions.prospective_ledger.validation import PredictionValidationError


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("predictions", "manifest", "artifact"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--information-cutoff-at", required=True, type=parse_timestamp)
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        records = load_predictions(
            args.predictions,
            args.manifest,
            args.artifact,
            information_cutoff_at=args.information_cutoff_at,
        )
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
    print("PROSPECTIVE PREDICTION LEDGER V1")
    print(f"Model: {records[0].model_name}")
    print(f"Season: {records[0].season}")
    print(f"Week: {records[0].week}")
    for field in ("attempted", "inserted", "already_published", "conflicts"):
        print(f"{field}: {getattr(result, field)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
