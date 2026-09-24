"""Read-only independent checks for the shared game-level model matrix."""

import argparse

from sqlalchemy import text

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_pbp.definitions import normalize_seasons
from nfl_quant.models.game_feature_matrix.repository import load_matrix_sources, load_stored_matrix
from nfl_quant.models.game_feature_matrix.validation import validate_matrix


def main() -> None:
    """Report invariant violations and physical counts/timestamps without writing."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, default=[2018])
    seasons = normalize_seasons(parser.parse_args().seasons)
    failures = 0
    engine = build_engine()
    try:
        with engine.connect() as connection:
            connection = connection.execution_options(isolation_level="REPEATABLE READ")
            with connection.begin():
                connection.execute(text("SET TRANSACTION READ ONLY"))
                for season in seasons:
                    sources = load_matrix_sources(connection, season=season)
                    stored = load_stored_matrix(connection, season=season)
                    violations = validate_matrix(sources, stored)
                    failures += len(violations)
                    print(f"Season {season}: {len(violations)} invariant violations")
                    print(f"Target games: {len(sources)}")
                    print(f"Matrix rows: {len(stored)}")
                    latest = max((row["updated_at"] for row in stored), default=None)
                    print(f"MAX(updated_at): {latest}")
                    for violation in violations[:20]:
                        print(violation)
    finally:
        engine.dispose()
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
