"""Publish a requested season transactionally without deleting retained context."""

from dataclasses import dataclass

from nfl_quant.features.team_game_pbp.definitions import normalize_seasons
from nfl_quant.features.team_game_qb_context.builder import build_context_rows
from nfl_quant.features.team_game_qb_context.repository import (
    count_raw_partition_rows,
    load_inputs,
    upsert_rows,
)


@dataclass(frozen=True)
class PublicationResult:
    target_games: int
    feature_rows: int
    rows_changed: int


def publish_qb_context(engine, seasons):
    games_count = row_count = changed = 0
    for season in normalize_seasons(seasons):
        with engine.connect() as connection:
            connection = connection.execution_options(isolation_level="REPEATABLE READ")
            with connection.begin():
                games, sources, _ = load_inputs(connection, season)
                target_ids = {g["game_id"] for g in games if g["season"] == season}
                if not target_ids:
                    continue
                if count_raw_partition_rows(connection, season) == 0:
                    raise ValueError(
                        f"No raw depth-chart source rows exist for season {season}; "
                        "run ingestion first."
                    )
                rows = [r for r in build_context_rows(games, sources) if r["game_id"] in target_ids]
                changed += upsert_rows(connection, rows)
                games_count += len(target_ids)
                row_count += len(rows)
    return PublicationResult(games_count, row_count, changed)
