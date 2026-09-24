"""Persistence operations for Game Venue Override V1."""

from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.engine import Connection

from nfl_quant.core.venues.override_reference_v1 import (
    REFERENCE_SOURCE,
    REFERENCE_VERSION,
    GameVenueOverrideReference,
)
from nfl_quant.core.venues.repository import (
    find_venue_id_by_key,
    get_source_id,
)

FIND_GAME_EXTERNAL_ID_SQL = text(
    """
    SELECT game_id
    FROM core.game_external_id
    WHERE source_id = :source_id
      AND external_id = :source_game_id
    """
)


UPSERT_GAME_VENUE_OVERRIDE_SQL = text(
    """
    INSERT INTO core.game_venue_override (
        source_id,
        source_game_id,
        venue_id,
        reason_code,
        reference_source,
        reference_version,
        source_fingerprint
    )
    VALUES (
        :source_id,
        :source_game_id,
        :venue_id,
        :reason_code,
        :reference_source,
        :reference_version,
        :source_fingerprint
    )
    ON CONFLICT (
        source_id,
        source_game_id
    )
    DO UPDATE SET
        venue_id = EXCLUDED.venue_id,
        reason_code = EXCLUDED.reason_code,
        reference_source = EXCLUDED.reference_source,
        reference_version = EXCLUDED.reference_version,
        source_fingerprint = EXCLUDED.source_fingerprint,
        updated_at = CURRENT_TIMESTAMP
    WHERE
        core.game_venue_override.venue_id
            IS DISTINCT FROM EXCLUDED.venue_id
        OR core.game_venue_override.reason_code
            IS DISTINCT FROM EXCLUDED.reason_code
        OR core.game_venue_override.reference_source
            IS DISTINCT FROM EXCLUDED.reference_source
        OR core.game_venue_override.reference_version
            IS DISTINCT FROM EXCLUDED.reference_version
        OR core.game_venue_override.source_fingerprint
            IS DISTINCT FROM EXCLUDED.source_fingerprint
    """
)


def require_game_external_id(
    connection: Connection,
    *,
    source_id: int,
    source_game_id: str,
) -> int:
    """Require one canonical game mapping for a source game."""

    game_id = connection.execute(
        FIND_GAME_EXTERNAL_ID_SQL,
        {
            "source_id": source_id,
            "source_game_id": source_game_id,
        },
    ).scalar_one_or_none()

    if game_id is None:
        raise ValueError(
            "Missing canonical game mapping for "
            f"source_game_id={source_game_id!r}"
        )

    return int(
        game_id
    )


def override_values(
    override: GameVenueOverrideReference,
    *,
    source_id: int,
    venue_id: int,
) -> dict:
    """Return persistence values for one frozen correction."""

    return {
        "source_id": source_id,
        "source_game_id": override.source_game_id,
        "venue_id": venue_id,
        "reason_code": override.reason_code,
        "reference_source": REFERENCE_SOURCE,
        "reference_version": REFERENCE_VERSION,
        "source_fingerprint": (
            override.source_fingerprint
        ),
    }


def synchronize_game_venue_overrides(
    connection: Connection,
    *,
    overrides: Sequence[
        GameVenueOverrideReference
    ],
) -> tuple[int, int]:
    """Synchronize frozen source-game venue corrections."""

    source_ids: dict[str, int] = {}
    venue_ids: dict[str, int] = {}

    changed = 0

    for override in overrides:
        source_id = source_ids.get(
            override.source_code
        )

        if source_id is None:
            source_id = get_source_id(
                connection,
                override.source_code,
            )

            source_ids[
                override.source_code
            ] = source_id

        venue_id = venue_ids.get(
            override.venue_key
        )

        if venue_id is None:
            venue_id = find_venue_id_by_key(
                connection,
                venue_key=override.venue_key,
            )

            if venue_id is None:
                raise ValueError(
                    "Missing canonical venue for "
                    f"{override.venue_key}"
                )

            venue_ids[
                override.venue_key
            ] = venue_id

        require_game_external_id(
            connection,
            source_id=source_id,
            source_game_id=(
                override.source_game_id
            ),
        )

        changed += connection.execute(
            UPSERT_GAME_VENUE_OVERRIDE_SQL,
            override_values(
                override,
                source_id=source_id,
                venue_id=venue_id,
            ),
        ).rowcount

    return (
        len(overrides),
        changed,
    )