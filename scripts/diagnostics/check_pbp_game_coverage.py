"""Validate persisted NFLverse PBP coverage against canonical Core games."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from sqlalchemy import bindparam, text

from nfl_quant.db.engine import build_engine

SOURCE_ID_SQL = text(
    """
    SELECT source_id
    FROM meta.source
    WHERE source_code = 'nflverse'
    """
)


RAW_SUMMARY_SQL = text(
    """
    SELECT
        COUNT(*) AS rows,
        COUNT(DISTINCT source_game_id) AS games
    FROM raw.nflverse_pbp
    WHERE source_id = :source_id
      AND season IN :seasons
    """
).bindparams(
    bindparam("seasons", expanding=True),
)


RAW_BY_SEASON_SQL = text(
    """
    SELECT
        season,
        COUNT(DISTINCT source_game_id) AS games,
        COUNT(*) AS rows
    FROM raw.nflverse_pbp
    WHERE source_id = :source_id
      AND season IN :seasons
    GROUP BY season
    ORDER BY season
    """
).bindparams(
    bindparam("seasons", expanding=True),
)


CORE_BY_STATUS_SQL = text(
    """
    SELECT
        game_status,
        COUNT(*) AS games
    FROM core.game
    WHERE season IN :seasons
    GROUP BY game_status
    ORDER BY game_status
    """
).bindparams(
    bindparam("seasons", expanding=True),
)


UNRESOLVED_RAW_GAME_IDS_SQL = text(
    """
    SELECT DISTINCT
        p.source_game_id
    FROM raw.nflverse_pbp AS p
    LEFT JOIN core.game_external_id AS ge
      ON ge.source_id = p.source_id
     AND ge.external_id = p.source_game_id
    WHERE p.source_id = :source_id
      AND p.season IN :seasons
      AND ge.game_id IS NULL
    ORDER BY p.source_game_id
    """
).bindparams(
    bindparam("seasons", expanding=True),
)


FINAL_WITHOUT_EXTERNAL_ID_SQL = text(
    """
    SELECT
        g.game_id
    FROM core.game AS g
    LEFT JOIN core.game_external_id AS ge
      ON ge.game_id = g.game_id
     AND ge.source_id = :source_id
    WHERE g.season IN :seasons
      AND g.game_status = 'final'
      AND ge.external_id IS NULL
    ORDER BY g.game_id
    """
).bindparams(
    bindparam("seasons", expanding=True),
)


FINAL_MISSING_PBP_SQL = text(
    """
    SELECT
        ge.external_id
    FROM core.game AS g
    JOIN core.game_external_id AS ge
      ON ge.game_id = g.game_id
     AND ge.source_id = :source_id
    LEFT JOIN (
        SELECT DISTINCT
            source_game_id
        FROM raw.nflverse_pbp
        WHERE source_id = :source_id
          AND season IN :seasons
    ) AS p
      ON p.source_game_id = ge.external_id
    WHERE g.season IN :seasons
      AND g.game_status = 'final'
      AND p.source_game_id IS NULL
    ORDER BY ge.external_id
    """
).bindparams(
    bindparam("seasons", expanding=True),
)


NON_FINAL_PBP_GAME_IDS_SQL = text(
    """
    SELECT DISTINCT
        p.source_game_id
    FROM raw.nflverse_pbp AS p
    JOIN core.game_external_id AS ge
      ON ge.source_id = p.source_id
     AND ge.external_id = p.source_game_id
    JOIN core.game AS g
      ON g.game_id = ge.game_id
    WHERE p.source_id = :source_id
      AND p.season IN :seasons
      AND g.game_status <> 'final'
    ORDER BY p.source_game_id
    """
).bindparams(
    bindparam("seasons", expanding=True),
)


STRUCTURAL_INTEGER_SQL = text(
    """
    SELECT
        COUNT(*) FILTER (
            WHERE source_play_id IS NOT NULL
              AND source_play_id::numeric
                  <> trunc(source_play_id::numeric)
        ) AS play_id_non_integer,
        COUNT(*) FILTER (
            WHERE source_drive IS NOT NULL
              AND source_drive::numeric
                  <> trunc(source_drive::numeric)
        ) AS drive_non_integer,
        COUNT(*) FILTER (
            WHERE qtr IS NOT NULL
              AND qtr::numeric
                  <> trunc(qtr::numeric)
        ) AS qtr_non_integer,
        COUNT(*) FILTER (
            WHERE down IS NOT NULL
              AND down::numeric
                  <> trunc(down::numeric)
        ) AS down_non_integer
    FROM raw.nflverse_pbp
    WHERE source_id = :source_id
      AND season IN :seasons
    """
).bindparams(
    bindparam("seasons", expanding=True),
)


def parse_args(
    argv: Sequence[str] | None = None,
) -> argparse.Namespace:
    """Parse season selection."""

    parser = argparse.ArgumentParser(
        description=("Validate persisted NFLverse PBP coverage against canonical Core games."),
    )

    parser.add_argument(
        "--seasons",
        nargs="+",
        type=int,
        required=True,
        help="NFL seasons to validate.",
    )

    return parser.parse_args(argv)


def main() -> None:
    """Validate persisted PBP identity and canonical-game coverage."""

    args = parse_args()

    seasons = sorted(set(args.seasons))

    engine = build_engine()

    try:
        with engine.connect().execution_options(
            isolation_level="REPEATABLE READ",
        ) as connection:
            with connection.begin():
                connection.execute(
                    text("SET TRANSACTION READ ONLY"),
                )

                source_id = connection.execute(
                    SOURCE_ID_SQL,
                ).scalar_one()

                params = {
                    "source_id": source_id,
                    "seasons": seasons,
                }

                raw_summary = (
                    connection.execute(
                        RAW_SUMMARY_SQL,
                        params,
                    )
                    .mappings()
                    .one()
                )

                raw_by_season = (
                    connection.execute(
                        RAW_BY_SEASON_SQL,
                        params,
                    )
                    .mappings()
                    .all()
                )

                core_by_status = (
                    connection.execute(
                        CORE_BY_STATUS_SQL,
                        {"seasons": seasons},
                    )
                    .mappings()
                    .all()
                )

                unresolved = list(
                    connection.execute(
                        UNRESOLVED_RAW_GAME_IDS_SQL,
                        params,
                    ).scalars(),
                )

                final_without_external_id = list(
                    connection.execute(
                        FINAL_WITHOUT_EXTERNAL_ID_SQL,
                        params,
                    ).scalars(),
                )

                final_missing_pbp = list(
                    connection.execute(
                        FINAL_MISSING_PBP_SQL,
                        params,
                    ).scalars(),
                )

                non_final_pbp_games = list(
                    connection.execute(
                        NON_FINAL_PBP_GAME_IDS_SQL,
                        params,
                    ).scalars(),
                )

                structural = (
                    connection.execute(
                        STRUCTURAL_INTEGER_SQL,
                        params,
                    )
                    .mappings()
                    .one()
                )

    finally:
        engine.dispose()

    core_status = {row["game_status"]: int(row["games"]) for row in core_by_status}

    final_games = core_status.get("final", 0)
    scheduled_games = core_status.get("scheduled", 0)
    core_games = sum(core_status.values())

    print("\nPBP GAME COVERAGE")
    print(f"Requested seasons:       {seasons}")
    print(f"Raw PBP rows:            {raw_summary['rows']}")
    print(f"Raw PBP game IDs:        {raw_summary['games']}")
    print(f"Core game IDs:           {core_games}")
    print(f"Final Core games:        {final_games}")
    print(f"Scheduled Core games:    {scheduled_games}")
    print(f"Unresolved in Core:      {len(unresolved)}")
    print(f"Final without ext ID:   {len(final_without_external_id)}")
    print(f"Final missing from PBP:  {len(final_missing_pbp)}")
    print(f"Non-final games with PBP:{len(non_final_pbp_games):>4}")

    print("\nRAW PBP BY SEASON")

    for row in raw_by_season:
        print(f"{row['season']}: {row['games']} games, {row['rows']} rows")

    print("\nSTRUCTURAL INTEGER INTEGRITY")
    print(f"play_id: {structural['play_id_non_integer']} non-integer rows")
    print(f"drive:   {structural['drive_non_integer']} non-integer rows")
    print(f"qtr:     {structural['qtr_non_integer']} non-integer rows")
    print(f"down:    {structural['down_non_integer']} non-integer rows")

    if unresolved:
        print("\nUnresolved raw PBP game IDs:")

        for game_id in unresolved[:20]:
            print(game_id)

    if final_without_external_id:
        print("\nFinal Core games without NFLverse external ID:")

        for game_id in final_without_external_id[:20]:
            print(game_id)

    if final_missing_pbp:
        print("\nFinal Core games missing from raw PBP:")

        for game_id in final_missing_pbp[:20]:
            print(game_id)

    if non_final_pbp_games:
        print("\nNon-final Core games already containing raw PBP:")

        for game_id in non_final_pbp_games[:20]:
            print(game_id)

    integer_violations = sum(
        int(structural[column])
        for column in (
            "play_id_non_integer",
            "drive_non_integer",
            "qtr_non_integer",
            "down_non_integer",
        )
    )

    violation_count = (
        len(unresolved)
        + len(final_without_external_id)
        + len(final_missing_pbp)
        + integer_violations
    )

    if violation_count:
        print(f"\nPBP GAME COVERAGE: FAIL ({violation_count} violations)")
        raise SystemExit(1)

    print("\nPBP GAME COVERAGE: PASS")


if __name__ == "__main__":
    main()
