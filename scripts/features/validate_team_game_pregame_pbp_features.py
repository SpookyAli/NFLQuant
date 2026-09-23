"""Read-only validation of target grain and strict pregame history provenance."""

import argparse
from pathlib import Path

from sqlalchemy import text

from nfl_quant.db.engine import build_engine
from nfl_quant.features.team_game_pbp.definitions import (
    TEAM_GAME_PBP_FEATURE_VERSION,
    normalize_seasons,
)
from nfl_quant.features.team_game_pregame_pbp.definitions import (
    TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
)

SUMMARY_SQL = text("""
    SELECT count(*) AS feature_rows, max(f.updated_at) AS max_updated_at
    FROM features.team_game_pregame_pbp AS f
    JOIN core.game AS g ON g.game_id = f.game_id
    WHERE g.season = :season AND f.feature_version = :feature_version
""")


def main() -> None:
    """Compare independent SQL history sets against stored rows, without writes."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, default=[2018])
    seasons = normalize_seasons(parser.parse_args().seasons)
    validation = text(
        Path(__file__).with_name("validate_team_game_pregame_pbp.sql").read_text(encoding="utf-8")
    )
    failures = 0
    engine = build_engine()
    try:
        with engine.connect() as connection:
            connection = connection.execution_options(isolation_level="REPEATABLE READ")
            with connection.begin():
                connection.execute(text("SET TRANSACTION READ ONLY"))
                for season in seasons:
                    parameters = {
                        "season": season,
                        "feature_version": TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
                        "source_feature_version": TEAM_GAME_PBP_FEATURE_VERSION,
                    }
                    violations = connection.execute(validation, parameters).mappings().all()
                    summary = connection.execute(SUMMARY_SQL, parameters).mappings().one()
                    failures += len(violations)
                    print(f"Season {season}: {len(violations)} invariant violations")
                    print(f"Feature rows: {summary['feature_rows']}")
                    print(f"MAX(updated_at): {summary['max_updated_at']}")
                    for violation in violations[:20]:
                        print(dict(violation))
    finally:
        engine.dispose()
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
