"""Publish canonical NFL games from NFLverse raw schedules."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.engine import Engine

from nfl_quant.core.games.normalization import (
    build_kickoff_at,
    derive_game_status,
    normalize_game_type,
    normalize_neutral_site,
)
from nfl_quant.core.games.repository import (
    load_latest_raw_games,
    load_team_mappings,
    upsert_game,
    upsert_game_external_id,
    upsert_game_result,
)
from nfl_quant.core.teams.repository import get_source_id


@dataclass(frozen=True, slots=True)
class TeamMapping:
    """Resolved external-team mapping."""

    team_id: int
    valid_from: date | None
    valid_to: date | None


@dataclass(frozen=True, slots=True)
class GamePublicationResult:
    """Summary of one Core Game Publisher run."""

    source_id: int
    source_records: int
    games_synced: int
    results_synced: int
    scheduled_games: int


def normalize_seasons(
    seasons: Sequence[int],
) -> tuple[int, ...]:
    """Return a stable, unique season sequence."""

    normalized = tuple(
        sorted({int(season) for season in seasons})
    )

    if not normalized:
        raise ValueError(
            "At least one season is required."
        )

    return normalized


def build_team_mapping_index(
    rows: Sequence[Mapping[str, Any]],
) -> dict[str, TeamMapping]:
    """Index source-team mappings by external identifier."""

    return {
        str(row["external_id"]): TeamMapping(
            team_id=int(row["team_id"]),
            valid_from=row["valid_from"],
            valid_to=row["valid_to"],
        )
        for row in rows
    }


def resolve_team_id(
    mappings: Mapping[str, TeamMapping],
    *,
    external_id: str,
    game_date: date,
) -> int:
    """Resolve one source team code for a specific game date."""

    mapping = mappings.get(external_id)

    if mapping is None:
        raise ValueError(
            f"No canonical mapping for NFLverse team: {external_id}"
        )

    if (
        mapping.valid_from is not None
        and game_date < mapping.valid_from
    ):
        raise ValueError(
            f"NFLverse team mapping is not yet valid: {external_id}"
        )

    if (
        mapping.valid_to is not None
        and game_date > mapping.valid_to
    ):
        raise ValueError(
            f"NFLverse team mapping has expired: {external_id}"
        )

    return mapping.team_id


def publish_core_games(
    engine: Engine,
    seasons: Sequence[int],
) -> GamePublicationResult:
    """Publish latest NFLverse schedule records into canonical Core tables."""

    normalized_seasons = normalize_seasons(
        seasons
    )

    with engine.begin() as connection:
        source_id = get_source_id(
            connection,
            "nflverse",
        )

        raw_games = load_latest_raw_games(
            connection,
            source_id=source_id,
            seasons=normalized_seasons,
        )

        mapping_rows = load_team_mappings(
            connection,
            source_id=source_id,
        )

        team_mappings = build_team_mapping_index(
            mapping_rows
        )

        games_synced = 0
        results_synced = 0
        scheduled_games = 0

        for raw_game in raw_games:
            gameday = raw_game["gameday"]
            gametime = raw_game["gametime"]

            if gameday is None or gametime is None:
                raise ValueError(
                    "NFLverse game is missing gameday or gametime: "
                    f"{raw_game['source_game_id']}"
                )

            source_game_id = str(
                raw_game["source_game_id"]
            )

            home_code = str(
                raw_game["home_team"]
            )
            away_code = str(
                raw_game["away_team"]
            )

            home_team_id = resolve_team_id(
                team_mappings,
                external_id=home_code,
                game_date=gameday,
            )

            away_team_id = resolve_team_id(
                team_mappings,
                external_id=away_code,
                game_date=gameday,
            )

            phase = normalize_game_type(
                str(raw_game["game_type"])
            )

            home_score = raw_game["home_score"]
            away_score = raw_game["away_score"]

            game_status = derive_game_status(
                home_score,
                away_score,
            )

            game_values = {
                "season": int(raw_game["season"]),
                "season_phase": phase.season_phase,
                "week": raw_game["week"],
                "round_code": phase.round_code,
                "kickoff_at": build_kickoff_at(
                    gameday,
                    gametime,
                ),
                "home_team_id": home_team_id,
                "away_team_id": away_team_id,
                "venue_name": raw_game["stadium"],
                "neutral_site": normalize_neutral_site(
                    raw_game["location"]
                ),
                "game_status": game_status,
            }

            game_id = upsert_game(
                connection,
                source_id=source_id,
                external_id=source_game_id,
                values=game_values,
            )

            upsert_game_external_id(
                connection,
                game_id=game_id,
                source_id=source_id,
                external_id=source_game_id,
            )

            games_synced += 1

            if game_status == "final":
                upsert_game_result(
                    connection,
                    game_id=game_id,
                    source_id=source_id,
                    ingestion_run_id=int(
                        raw_game["ingestion_run_id"]
                    ),
                    home_score=int(home_score),
                    away_score=int(away_score),
                )

                results_synced += 1
            else:
                scheduled_games += 1

    return GamePublicationResult(
        source_id=source_id,
        source_records=len(raw_games),
        games_synced=games_synced,
        results_synced=results_synced,
        scheduled_games=scheduled_games,
    )