from nfl_quant.core.venues.override_reference_v1 import (
    GAME_VENUE_OVERRIDE_BY_SOURCE_GAME,
    REFERENCE_SOURCE,
    REFERENCE_VERSION,
)
from nfl_quant.core.venues.override_repository import (
    UPSERT_GAME_VENUE_OVERRIDE_SQL,
    override_values,
)


def test_override_values_preserve_frozen_evidence() -> None:
    override = GAME_VENUE_OVERRIDE_BY_SOURCE_GAME[
        (
            "nflverse",
            "2025_04_MIN_PIT",
        )
    ]

    values = override_values(
        override,
        source_id=1,
        venue_id=40,
    )

    assert values["source_id"] == 1
    assert values["source_game_id"] == (
        "2025_04_MIN_PIT"
    )
    assert values["venue_id"] == 40
    assert values["reason_code"] == (
        "incorrect_raw_stadium_id"
    )
    assert values["reference_source"] == (
        REFERENCE_SOURCE
    )
    assert values["reference_version"] == (
        REFERENCE_VERSION
    )
    assert values["source_fingerprint"] == (
        override.source_fingerprint
    )


def test_override_upsert_is_semantically_idempotent() -> None:
    sql = " ".join(
        str(
            UPSERT_GAME_VENUE_OVERRIDE_SQL
        ).split()
    )

    assert (
        "ON CONFLICT ( source_id, source_game_id )"
        in sql
        or
        "ON CONFLICT (source_id, source_game_id)"
        in sql
    )

    assert "IS DISTINCT FROM" in sql

    assert (
        "updated_at = CURRENT_TIMESTAMP"
        in sql
    )