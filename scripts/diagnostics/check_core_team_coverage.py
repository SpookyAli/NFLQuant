"""Check that every raw NFLverse team code resolves to core."""

from sqlalchemy import text

from nfl_quant.db.engine import build_engine

QUERY = text(
    """
    WITH raw_codes AS (
        SELECT home_team AS external_id
        FROM raw.nflverse_schedule

        UNION

        SELECT away_team AS external_id
        FROM raw.nflverse_schedule
    )
    SELECT raw_codes.external_id
    FROM raw_codes
    CROSS JOIN meta.source source
    LEFT JOIN core.team_external_id mapping
        ON mapping.source_id = source.source_id
        AND mapping.external_id = raw_codes.external_id
    WHERE source.source_code = 'nflverse'
      AND mapping.team_external_id IS NULL
    ORDER BY raw_codes.external_id
    """
)


def main() -> None:
    engine = build_engine()

    try:
        with engine.connect() as connection:
            unmapped = connection.execute(
                QUERY
            ).scalars().all()
    finally:
        engine.dispose()

    print(f"Unmapped NFLverse team codes: {len(unmapped)}")

    for external_id in unmapped:
        print(external_id)


if __name__ == "__main__":
    main()