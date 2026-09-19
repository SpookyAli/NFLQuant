"""Canonical NFL team registry synchronization."""

from dataclasses import dataclass

from sqlalchemy.engine import Engine

from nfl_quant.core.teams.definitions import (
    CANONICAL_TEAMS,
    NFLVERSE_TEAM_MAPPINGS,
)
from nfl_quant.core.teams.repository import (
    get_source_id,
    upsert_canonical_teams,
    upsert_nflverse_mappings,
)


@dataclass(frozen=True, slots=True)
class TeamSyncResult:
    """Summary of one canonical team synchronization."""

    source_id: int
    canonical_teams: int
    external_mappings: int


def sync_core_teams(engine: Engine) -> TeamSyncResult:
    """Synchronize canonical teams and NFLverse mappings."""

    with engine.begin() as connection:
        source_id = get_source_id(
            connection,
            "nflverse",
        )

        team_ids = upsert_canonical_teams(
            connection,
            CANONICAL_TEAMS,
        )

        external_mappings = upsert_nflverse_mappings(
            connection,
            source_id=source_id,
            mappings=NFLVERSE_TEAM_MAPPINGS,
            team_ids=team_ids,
        )

    return TeamSyncResult(
        source_id=source_id,
        canonical_teams=len(team_ids),
        external_mappings=external_mappings,
    )