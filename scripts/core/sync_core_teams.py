"""CLI for synchronizing canonical NFL teams."""

from nfl_quant.core.teams.sync import sync_core_teams
from nfl_quant.db.engine import build_engine


def main() -> None:
    """Synchronize canonical teams into PostgreSQL."""

    engine = build_engine()

    try:
        result = sync_core_teams(engine)
    finally:
        engine.dispose()

    print("\nCORE TEAM SYNC")
    print(f"Source ID:          {result.source_id}")
    print(f"Canonical teams:    {result.canonical_teams}")
    print(f"External mappings:  {result.external_mappings}")


if __name__ == "__main__":
    main()