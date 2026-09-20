"""Independent read-only QB1 audit, with optional before/after no-op baseline."""

import argparse
import json
from pathlib import Path

from sqlalchemy import text

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_pbp.definitions import normalize_seasons
from nfl_quant.features.team_game_qb_context.repository import (
    count_raw_partition_rows,
    load_inputs,
    load_stored,
)
from nfl_quant.features.team_game_qb_context.validation import (
    no_op_snapshot,
    validate_context,
    validate_no_op,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    parser.add_argument("--write-baseline", type=Path)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    seasons = normalize_seasons(args.seasons)
    engine, failures, all_rows = build_engine(), [], []
    try:
        with engine.connect() as connection:
            connection = connection.execution_options(isolation_level="REPEATABLE READ")
            with connection.begin():
                connection.execute(text("SET TRANSACTION READ ONLY"))
                for season in seasons:
                    games, sources, players = load_inputs(connection, season)
                    stored = load_stored(connection, season)
                    count = count_raw_partition_rows(connection, season)
                    report = validate_context(
                        games,
                        sources,
                        stored,
                        players,
                        [season],
                        raw_partition_counts={season: count},
                    )
                    print(json.dumps({"season": season, **report}, indent=2))
                    failures.extend(report["violations"])
                    all_rows.extend(stored)
    finally:
        engine.dispose()
    print(f"MAX(updated_at): {max((r['updated_at'] for r in all_rows), default=None)}")
    snapshot = {"seasons": list(seasons), "rows": no_op_snapshot(all_rows)}
    if args.baseline:
        failures.extend(validate_no_op(json.loads(args.baseline.read_text()), snapshot))
    if failures:
        print(f"Validation FAILED: {len(failures)} violations")
        for failure in failures[:20]:
            print(failure)
        raise SystemExit(1)
    if args.write_baseline:
        args.write_baseline.parent.mkdir(parents=True, exist_ok=True)
        args.write_baseline.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n")
    print("Validation passed.")


if __name__ == "__main__":
    main()
