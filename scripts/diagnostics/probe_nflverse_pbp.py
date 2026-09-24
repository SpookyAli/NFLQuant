"""Inspect NFLverse play-by-play data before building the ingestion pipeline."""

from collections.abc import Sequence

import nflreadpy as nfl
import polars as pl

PROBE_SEASONS: Sequence[int] = tuple(range(2018, 2026))

KEY_COLUMNS = (
    "play_id",
    "game_id",
    "old_game_id",
    "season_type",
    "week",
    "home_team",
    "away_team",
    "posteam",
    "defteam",
    "drive",
    "qtr",
    "down",
    "time",
    "ydstogo",
    "yardline_100",
    "desc",
    "play_type",
    "yards_gained",
)

MODEL_COLUMNS = (
    "shotgun",
    "no_huddle",
    "qb_dropback",
    "qb_scramble",
    "pass_length",
    "pass_location",
    "air_yards",
    "yards_after_catch",
    "run_location",
    "run_gap",
    "score_differential",
    "ep",
    "epa",
    "wp",
    "wpa",
)


def print_duplicate_count(
    pbp: pl.DataFrame,
    columns: list[str],
    label: str,
) -> None:
    """Print duplicate count for a candidate play identity."""

    if not all(
        column in pbp.columns
        for column in columns
    ):
        print(f"{label}: unavailable")
        return

    duplicate_groups = (
        pbp.group_by(columns)
        .len()
        .filter(
            pl.col("len") > 1
        )
    )

    duplicate_rows = (
        duplicate_groups["len"].sum()
        if duplicate_groups.height
        else 0
    )

    print(
        f"{label}: "
        f"{duplicate_groups.height} duplicate groups, "
        f"{duplicate_rows} rows involved"
    )


def main() -> None:
    """Load and inspect NFLverse play-by-play data."""

    pbp = nfl.load_pbp(
        list(PROBE_SEASONS)
    )

    print("\n=== NFLVERSE PBP PROBE ===")
    print(
        f"Seasons: {list(PROBE_SEASONS)}"
    )
    print(f"Rows: {pbp.height}")
    print(
        f"Columns: {len(pbp.columns)}"
    )

    print("\n=== EXPECTED COLUMN CHECK ===")

    expected_columns = (
        *KEY_COLUMNS,
        *MODEL_COLUMNS,
    )

    available_columns = [
        column
        for column in expected_columns
        if column in pbp.columns
    ]

    missing_columns = [
        column
        for column in expected_columns
        if column not in pbp.columns
    ]

    print(
        f"Available: {available_columns}"
    )
    print(
        f"Missing: {missing_columns}"
    )

    print("\n=== KEY COLUMN SCHEMA ===")

    for column in available_columns:
        print(
            f"{column}: "
            f"{pbp.schema[column]}"
        )

    print("\n=== ROWS BY SEASON ===")

    if "season" in pbp.columns:
        print(
            pbp.group_by("season")
            .len()
            .sort("season")
        )

    print(
        "\n=== UNIQUE GAMES BY SEASON ==="
    )

    if all(
        column in pbp.columns
        for column in (
            "season",
            "game_id",
        )
    ):
        print(
            pbp.group_by("season")
            .agg(
                pl.col("game_id")
                .n_unique()
                .alias("games")
            )
            .sort("season")
        )

    print(
        "\n=== ROWS BY SEASON TYPE ==="
    )

    if "season_type" in pbp.columns:
        print(
            pbp.group_by(
                "season_type"
            )
            .len()
            .sort("season_type")
        )

    print("\n=== UNIQUE GAMES ===")

    if "game_id" in pbp.columns:
        print(
            pbp.select(
                pl.col(
                    "game_id"
                ).n_unique()
            )
        )

    print("\n=== PLAY TYPES ===")

    if "play_type" in pbp.columns:
        print(
            pbp.group_by(
                "play_type"
            )
            .len()
            .sort(
                "len",
                descending=True,
            )
        )

    print(
        "\n=== NULL COUNTS FOR KEY COLUMNS ==="
    )

    for column in KEY_COLUMNS:
        if column in pbp.columns:
            print(
                f"{column}: "
                f"{pbp[column].null_count()}"
            )

    print(
        "\n=== PLAY ID INTEGRITY ==="
    )

    if "play_id" in pbp.columns:
        non_integer_play_ids = (
            pbp.filter(
                pl.col(
                    "play_id"
                ).is_not_null()
                & (
                    pl.col("play_id")
                    != pl.col(
                        "play_id"
                    ).floor()
                )
            )
        )

        print(
            "Non-integer play_id rows: "
            f"{non_integer_play_ids.height}"
        )

    print(
        "\n=== CANDIDATE PLAY IDENTITY ==="
    )

    print_duplicate_count(
        pbp,
        [
            "game_id",
            "play_id",
        ],
        "game_id + play_id",
    )

    print_duplicate_count(
        pbp,
        [
            "game_id",
            "drive",
            "play_id",
        ],
        "game_id + drive + play_id",
    )

    print(
        "\n=== GAME ID FORMAT SAMPLE ==="
    )

    if "game_id" in pbp.columns:
        print(
            pbp.select(
                "game_id"
            )
            .unique()
            .sort("game_id")
            .head(20)
        )

    sample_columns = [
        column
        for column in (
            "game_id",
            "drive",
            "play_id",
            "qtr",
            "down",
            "time",
            "posteam",
            "defteam",
            "play_type",
            "yards_gained",
            "epa",
            "desc",
        )
        if column in pbp.columns
    ]

    if sample_columns:
        print(
            "\n=== SAMPLE PLAYS ==="
        )

        print(
            pbp.select(
                sample_columns
            ).head(10)
        )

    if pbp.height:
        print(
            "\n=== FIRST RAW RECORD ==="
        )

        first_record = (
            pbp.head(1)
            .to_dicts()[0]
        )

        for key in sorted(
            first_record
        ):
            print(
                f"{key}: "
                f"{first_record[key]}"
            )


if __name__ == "__main__":
    main()