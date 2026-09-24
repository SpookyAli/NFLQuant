"""Read-only independent Matrix V2 validation, V1 parity, and rerun timestamp checks."""

import argparse
import json
from pathlib import Path

from sqlalchemy import text

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_pbp.definitions import normalize_seasons
from nfl_quant.models.game_feature_matrix.repository import load_stored_matrix as load_v1
from nfl_quant.models.game_feature_matrix_v2.repository import (
    load_matrix_sources,
    load_stored_matrix,
)
from nfl_quant.models.game_feature_matrix_v2.validation import no_op_snapshot, validate_matrix


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    parser.add_argument("--write-baseline", type=Path)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    seasons = normalize_seasons(args.seasons)
    engine, rows, failures = build_engine(), [], []
    try:
        with engine.connect() as connection:
            connection = connection.execution_options(isolation_level="REPEATABLE READ")
            with connection.begin():
                connection.execute(text("SET TRANSACTION READ ONLY"))
                for season in seasons:
                    stored = load_stored_matrix(connection, season=season)
                    report = validate_matrix(
                        load_matrix_sources(connection, season=season),
                        stored,
                        load_v1(connection, season=season),
                    )
                    rows.extend(stored)
                    failures.extend(report["violations"])
                    print(json.dumps({"season": season, **report}, indent=2))
    finally:
        engine.dispose()
    snapshot = {"seasons": list(seasons), "rows": no_op_snapshot(rows)}
    if args.baseline:
        before = json.loads(args.baseline.read_text())
        keys = before["rows"].keys() | snapshot["rows"].keys()
        changes = sum(before["rows"].get(k) != snapshot["rows"].get(k) for k in keys)
        print(f"V2 no-op changes: {changes}")
        if changes or before["seasons"] != snapshot["seasons"]:
            failures.append("V2 no-op baseline differs")
    else:
        print("V2 no-op changes: not checked (use --baseline after rerun)")
    if failures:
        raise SystemExit(1)
    if args.write_baseline:
        args.write_baseline.parent.mkdir(parents=True, exist_ok=True)
        args.write_baseline.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n")
    print("Validation passed.")


if __name__ == "__main__":
    main()
