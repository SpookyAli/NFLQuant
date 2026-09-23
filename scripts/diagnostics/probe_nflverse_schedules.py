"""Inspect the NFLverse schedules dataset before building the ingestion pipeline."""

from collections.abc import Sequence

import nflreadpy as nfl

PROBE_SEASONS: Sequence[int] = tuple(range(2018, 2026))

KEY_COLUMNS = (
    "game_id",
    "season",
    "game_type",
    "week",
    "gameday",
    "gametime",
    "away_team",
    "home_team",
    "away_score",
    "home_score",
    "stadium",
    "location",
    "roof",
    "surface",
    "temp",
    "wind",
    "spread_line",
    "total_line",
)

MARKET_COLUMNS = (
    "away_moneyline",
    "home_moneyline",
    "spread_line",
    "away_spread_odds",
    "home_spread_odds",
    "total_line",
    "under_odds",
    "over_odds",
)


def main() -> None:
    """Load and inspect NFLverse schedule data without writing to the database."""

    schedules = nfl.load_schedules(list(PROBE_SEASONS))

    print("\n=== ROWS BY SEASON ===")

    season_summary = schedules.group_by("season").len().sort("season")

    print(season_summary)

    print("\n=== GAME TYPES ===")

    print(schedules.select("game_type").unique().sort("game_type"))

    MARKET_COLUMNS = (
        "away_moneyline",
        "home_moneyline",
        "spread_line",
        "away_spread_odds",
        "home_spread_odds",
        "total_line",
        "under_odds",
        "over_odds",
    )

    print("\n=== MARKET COVERAGE ===")

    for column in MARKET_COLUMNS:
        if column in schedules.columns:
            non_null = schedules.height - schedules[column].null_count()
            coverage = non_null / schedules.height

            print(f"{column}: {non_null}/{schedules.height} ({coverage:.2%})")

    print("\n=== TEAM CODES BY SEASON ===")

    for season in sorted(schedules["season"].unique().to_list()):
        season_rows = schedules.filter(schedules["season"] == season)

        teams = set(season_rows["home_team"].drop_nulls().unique().to_list())

        teams.update(season_rows["away_team"].drop_nulls().unique().to_list())

        print(f"{season}: {sorted(teams)}")

    print("\n=== NFLVERSE SCHEDULE PROBE ===")
    print(f"Seasons: {list(PROBE_SEASONS)}")
    print(f"Rows: {schedules.height}")
    print(f"Columns: {len(schedules.columns)}")

    print("\n=== COLUMNS ===")
    for column in schedules.columns:
        print(column)

    print("\n=== SCHEMA ===")
    for column, dtype in schedules.schema.items():
        print(f"{column}: {dtype}")

    available_key_columns = [
        column for column in KEY_COLUMNS if column in schedules.columns
    ]

    missing_key_columns = [
        column for column in KEY_COLUMNS if column not in schedules.columns
    ]

    print("\n=== EXPECTED COLUMN CHECK ===")
    print(f"Available: {available_key_columns}")
    print(f"Missing: {missing_key_columns}")

    if available_key_columns:
        print("\n=== SAMPLE ===")
        print(
            schedules
            .select(available_key_columns)
            .head(5)
        )

    team_columns = [
        column
        for column in ("home_team", "away_team")
        if column in schedules.columns
    ]

    if team_columns:
        team_codes: set[str] = set()

        for column in team_columns:
            values = (
                schedules
                .select(column)
                .drop_nulls()
                .unique()
                .to_series()
                .to_list()
            )
            team_codes.update(str(value) for value in values)

        print("\n=== TEAM CODES ===")
        print(sorted(team_codes))

    print("\n=== NULL COUNTS FOR KEY COLUMNS ===")

    for column in available_key_columns:
        null_count = schedules[column].null_count()
        print(f"{column}: {null_count}")

    if schedules.height:
        print("\n=== FIRST RAW RECORD ===")
        print(schedules.head(1).to_dicts()[0])


if __name__ == "__main__":
    main()