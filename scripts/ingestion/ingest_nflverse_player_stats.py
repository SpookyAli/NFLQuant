"""Ingest explicitly requested weekly player-stat seasons into immutable RAW storage."""

import argparse

from nfl_quant.db.engine import build_engine
from nfl_quant.ingestion.nflverse.player_stats import ingest_player_stats, normalize_seasons
from nfl_quant.ingestion.nflverse.player_stats_contract import integer


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    parser.add_argument("--batch-size", type=int, default=1000)
    args = parser.parse_args()
    try:
        args.seasons = normalize_seasons(args.seasons)
        integer(args.batch_size, "batch_size", 1, 2147483647)
    except ValueError as exc:
        parser.error(str(exc))
    return args


def main():
    args = parse_args()
    engine = None
    try:
        engine = build_engine()
        result = ingest_player_stats(engine, args.seasons, batch_size=args.batch_size)
    except Exception:
        # Record failure class in meta; avoid secrets in exception messages.
        print("NFLVERSE PLAYER STATISTICS INGESTION FAILED; inspect ingestion-run metadata")
        return 1
    finally:
        if engine is not None:
            engine.dispose()
    print("NFLVERSE WEEKLY PLAYER STATISTICS INGESTION")
    for field in (
        "ingestion_run_id",
        "source_id",
        "seasons",
        "records_extracted",
        "new_versions_inserted",
        "existing_versions_reused",
        "observations_inserted",
    ):
        print(f"{field}: {getattr(result, field)}")
    for season, extras in result.additional_source_fields:
        print(f"Season {season} additional source fields: {', '.join(extras) or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
