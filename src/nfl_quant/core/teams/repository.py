"""Persistence operations for canonical NFL teams."""

from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.engine import Connection

from nfl_quant.core.teams.definitions import (
    CanonicalTeam,
    NFLverseTeamMapping,
)

UPSERT_TEAM_SQL = text(
    """
    INSERT INTO core.team (
        team_code,
        canonical_name,
        city,
        nickname,
        conference,
        division,
        is_active
    )
    VALUES (
        :team_code,
        :canonical_name,
        :city,
        :nickname,
        :conference,
        :division,
        :is_active
    )
    ON CONFLICT (team_code)
    DO UPDATE SET
        canonical_name = EXCLUDED.canonical_name,
        city = EXCLUDED.city,
        nickname = EXCLUDED.nickname,
        conference = EXCLUDED.conference,
        division = EXCLUDED.division,
        is_active = EXCLUDED.is_active,
        updated_at = CURRENT_TIMESTAMP
    RETURNING team_id
    """
)


FIND_SOURCE_SQL = text(
    """
    SELECT source_id
    FROM meta.source
    WHERE source_code = :source_code
    """
)


UPSERT_EXTERNAL_ID_SQL = text(
    """
    INSERT INTO core.team_external_id (
        team_id,
        source_id,
        external_id,
        valid_from,
        valid_to,
        is_primary
    )
    VALUES (
        :team_id,
        :source_id,
        :external_id,
        :valid_from,
        :valid_to,
        :is_primary
    )
    ON CONFLICT (source_id, external_id)
    DO UPDATE SET
        team_id = EXCLUDED.team_id,
        valid_from = EXCLUDED.valid_from,
        valid_to = EXCLUDED.valid_to,
        is_primary = EXCLUDED.is_primary
    """
)


def get_source_id(
    connection: Connection,
    source_code: str,
) -> int:
    """Return the registered source identifier."""

    source_id = connection.execute(
        FIND_SOURCE_SQL,
        {"source_code": source_code},
    ).scalar_one_or_none()

    if source_id is None:
        raise ValueError(
            f"Source is not registered: {source_code}"
        )

    return int(source_id)


def upsert_canonical_teams(
    connection: Connection,
    teams: Sequence[CanonicalTeam],
) -> dict[str, int]:
    """Synchronize canonical teams and return team IDs by canonical code."""

    team_ids: dict[str, int] = {}

    for team in teams:
        team_id = connection.execute(
            UPSERT_TEAM_SQL,
            {
                "team_code": team.team_code,
                "canonical_name": team.canonical_name,
                "city": team.city,
                "nickname": team.nickname,
                "conference": team.conference,
                "division": team.division,
                "is_active": team.is_active,
            },
        ).scalar_one()

        team_ids[team.team_code] = int(team_id)

    return team_ids


def upsert_nflverse_mappings(
    connection: Connection,
    *,
    source_id: int,
    mappings: Sequence[NFLverseTeamMapping],
    team_ids: dict[str, int],
) -> int:
    """Synchronize NFLverse-to-canonical team mappings."""

    synchronized = 0

    for mapping in mappings:
        team_id = team_ids.get(mapping.team_code)

        if team_id is None:
            raise ValueError(
                "NFLverse mapping targets unknown canonical team: "
                f"{mapping.team_code}"
            )

        connection.execute(
            UPSERT_EXTERNAL_ID_SQL,
            {
                "team_id": team_id,
                "source_id": source_id,
                "external_id": mapping.external_id,
                "valid_from": mapping.valid_from,
                "valid_to": mapping.valid_to,
                "is_primary": mapping.is_primary,
            },
        )

        synchronized += 1

    return synchronized