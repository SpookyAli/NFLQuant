"""Validate NFLverse PBP game coverage against canonical Core games."""

import nflreadpy as nfl
from sqlalchemy import text

from nfl_quant.db.engine import build_engine

SEASONS = list(range(2018, 2026))


CORE_GAME_IDS_SQL = text(
    """
    SELECT external_id
    FROM core.game_external_id
    WHERE source_id = (
        SELECT source_id
        FROM meta.source
        WHERE source_code = 'nflverse'
    )
    """
)


def count_non_integer_values(
    values: list[float | None],
) -> int:
    """Count non-null numeric values that are not integer-valued."""

    return sum(
        1
        for value in values
        if value is not None
        and value != int(value)
    )


def main() -> None:
    """Validate PBP identity and canonical-game coverage."""

    pbp = nfl.load_pbp(SEASONS)

    pbp_game_ids = set(
        pbp["game_id"].to_list()
    )

    engine = build_engine()

    try:
        with engine.connect() as connection:
            core_game_ids = set(
                connection.execute(
                    CORE_GAME_IDS_SQL
                ).scalars()
            )
    finally:
        engine.dispose()

    unresolved = sorted(
        pbp_game_ids - core_game_ids
    )

    missing_from_pbp = sorted(
        core_game_ids - pbp_game_ids
    )

    print("\nPBP GAME COVERAGE")
    print(
        f"PBP game IDs:       {len(pbp_game_ids)}"
    )
    print(
        f"Core game IDs:      {len(core_game_ids)}"
    )
    print(
        f"Unresolved in Core: {len(unresolved)}"
    )
    print(
        f"Missing from PBP:   {len(missing_from_pbp)}"
    )

    print(
        "\nSTRUCTURAL INTEGER INTEGRITY"
    )

    for column in (
        "play_id",
        "drive",
        "qtr",
        "down",
    ):
        values = pbp[column].to_list()

        print(
            f"{column}: "
            f"{count_non_integer_values(values)} "
            "non-integer rows"
        )

    if unresolved:
        print(
            "\nUnresolved PBP game IDs:"
        )

        for game_id in unresolved[:20]:
            print(game_id)

    if missing_from_pbp:
        print(
            "\nCore games missing from PBP:"
        )

        for game_id in missing_from_pbp[:20]:
            print(game_id)


if __name__ == "__main__":
    main()