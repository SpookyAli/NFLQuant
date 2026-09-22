"""Publish canonical team-season Venue Anchor V1."""

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.engine import Engine

from nfl_quant.core.venues.anchor_repository import (
    load_anchor_source_rows,
    load_venue_ids,
    synchronize_anchors,
)
from nfl_quant.core.venues.anchors import (
    build_anchor_rows,
)
from nfl_quant.core.venues.repository import (
    get_source_id,
)
from nfl_quant.features.team_game_pbp.definitions import (
    normalize_seasons,
)


@dataclass(frozen=True, slots=True)
class AnchorPublicationResult:
    seasons: int
    source_home_games: int
    team_season_anchors: int
    rows_changed: int


def publish_team_season_venue_anchors(
    engine: Engine,
    seasons,
) -> AnchorPublicationResult:
    """Publish season-atomic canonical venue anchors."""

    season_count = 0
    source_home_games = 0
    anchor_count = 0
    rows_changed = 0

    for season in normalize_seasons(
        seasons
    ):
        with engine.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection:
            with connection.begin():
                connection.execute(
                    text(
                        "SELECT pg_advisory_xact_lock("
                        "684221704, :season"
                        ")"
                    ),
                    {
                        "season": season,
                    },
                )

                source_id = get_source_id(
                    connection,
                    "nflverse",
                )

                source_rows = (
                    load_anchor_source_rows(
                        connection,
                        source_id=source_id,
                        season=season,
                    )
                )

                venue_ids = load_venue_ids(
                    connection,
                    source_id=source_id,
                )

                rows = build_anchor_rows(
                    source_rows,
                    venue_ids,
                )

                rows_changed += (
                    synchronize_anchors(
                        connection,
                        season=season,
                        rows=rows,
                    )
                )

                season_count += 1
                source_home_games += len(
                    source_rows
                )
                anchor_count += len(rows)

    return AnchorPublicationResult(
        seasons=season_count,
        source_home_games=source_home_games,
        team_season_anchors=anchor_count,
        rows_changed=rows_changed,
    )