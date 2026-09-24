"""Season-atomic Venue & Travel Context V1 publication."""

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.engine import Engine

from nfl_quant.core.venues.repository import (
    get_source_id,
)
from nfl_quant.features.team_game_pbp.definitions import (
    normalize_seasons,
    validate_batch_size,
)
from nfl_quant.features.venue_travel_context.builder import (
    build_rows,
)
from nfl_quant.features.venue_travel_context.repository import (
    build_anchor_map,
    build_venue_maps,
    load_anchors,
    load_target_games,
    load_venues,
    synchronize_game_venue,
    synchronize_team_travel,
)


@dataclass(frozen=True, slots=True)
class PublicationResult:
    seasons: int
    target_games: int
    game_venue_rows: int
    team_travel_rows: int
    game_venue_rows_changed: int
    team_travel_rows_changed: int


def publish_venue_travel_context(
    engine: Engine,
    seasons,
    *,
    batch_size: int = 1000,
) -> PublicationResult:
    """Publish Game Venue and Team Travel V1 atomically by season."""

    validate_batch_size(
        batch_size
    )

    season_count = 0
    target_games = 0
    game_venue_rows = 0
    team_travel_rows = 0
    game_changed = 0
    travel_changed = 0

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
                        "684221705, :season"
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

                games = load_target_games(
                    connection,
                    source_id=source_id,
                    season=season,
                )

                venues = load_venues(
                    connection,
                    source_id=source_id,
                )

                anchors = load_anchors(
                    connection,
                    season=season,
                )

                (
                    venues_by_stadium_id,
                    venues_by_id,
                ) = build_venue_maps(
                    venues
                )

                anchors_by_team = build_anchor_map(
                    anchors
                )

                (
                    season_game_rows,
                    season_travel_rows,
                ) = build_rows(
                    games,
                    venues_by_stadium_id=(
                        venues_by_stadium_id
                    ),
                    venues_by_id=venues_by_id,
                    anchors=anchors_by_team,
                )

                if len(
                    season_game_rows
                ) != len(games):
                    raise ValueError(
                        f"Season {season}: "
                        "Game Venue row count mismatch"
                    )

                if len(
                    season_travel_rows
                ) != 2 * len(games):
                    raise ValueError(
                        f"Season {season}: "
                        "Team Travel row count mismatch"
                    )

                game_changed += (
                    synchronize_game_venue(
                        connection,
                        season=season,
                        rows=season_game_rows,
                        batch_size=batch_size,
                    )
                )

                travel_changed += (
                    synchronize_team_travel(
                        connection,
                        season=season,
                        rows=season_travel_rows,
                        batch_size=batch_size,
                    )
                )

                season_count += 1
                target_games += len(games)
                game_venue_rows += len(
                    season_game_rows
                )
                team_travel_rows += len(
                    season_travel_rows
                )

    return PublicationResult(
        seasons=season_count,
        target_games=target_games,
        game_venue_rows=game_venue_rows,
        team_travel_rows=team_travel_rows,
        game_venue_rows_changed=game_changed,
        team_travel_rows_changed=travel_changed,
    )