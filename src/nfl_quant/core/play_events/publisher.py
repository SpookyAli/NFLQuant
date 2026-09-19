"""Publish latest NFLverse raw plays into canonical current-state events."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.engine import Engine

from nfl_quant.core.play_events.normalization import (
    build_event_values,
    build_game_mapping_index,
    build_team_mapping_index,
    normalize_seasons,
)
from nfl_quant.core.play_events.repository import (
    MAX_BATCH_SIZE,
    iter_latest_raw_play_batches,
    load_game_mappings,
    load_team_mappings,
    sync_external_ids,
    upsert_play_events,
)
from nfl_quant.core.teams.repository import get_source_id


@dataclass(frozen=True, slots=True)
class PlayEventPublicationResult:
    """Counts of selected source records and rows actually changed."""

    source_id: int
    source_records: int
    events_changed: int
    external_ids_changed: int


def publish_core_play_events(
    engine: Engine, seasons: Sequence[int], batch_size: int = 1000
) -> PlayEventPublicationResult:
    """Publish in bounded batches, committing each complete season atomically.

    Repeatable read keeps validation and set-based external-ID synchronization on
    the same raw/mapping snapshot. Concurrent conflicting publishers may raise a
    serialization error; rerun after the other publisher finishes in that case.
    Earlier seasons remain committed if a later season fails.
    """

    normalized_seasons = normalize_seasons(seasons)
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size <= 0:
        raise ValueError("batch_size must be a positive integer.")
    effective_batch_size = min(batch_size, MAX_BATCH_SIZE)
    source_records = events_changed = external_ids_changed = 0

    for season in normalized_seasons:
        with engine.connect() as connection:
            connection = connection.execution_options(isolation_level="REPEATABLE READ")
            with connection.begin():
                source_id = get_source_id(connection, "nflverse")
                games = build_game_mapping_index(
                    load_game_mappings(connection, source_id=source_id)
                )
                teams = build_team_mapping_index(
                    load_team_mappings(connection, source_id=source_id)
                )
                for raw_batch in iter_latest_raw_play_batches(
                    connection,
                    source_id=source_id,
                    season=season,
                    batch_size=effective_batch_size,
                ):
                    events = [build_event_values(raw, games, teams) for raw in raw_batch]
                    events_changed += upsert_play_events(connection, events)
                    source_records += len(raw_batch)
                external_ids_changed += sync_external_ids(
                    connection, source_id=source_id, season=season
                )

    return PlayEventPublicationResult(
        source_id, source_records, events_changed, external_ids_changed
    )
