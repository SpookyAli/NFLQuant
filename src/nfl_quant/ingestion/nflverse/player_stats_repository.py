"""Append-only RAW content versions and transactional snapshot memberships."""

from dataclasses import dataclass

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, insert

from nfl_quant.ingestion.nflverse.player_stats_contract import STATS, adapt_player_stats, integer

LOCK_NAMESPACE = 736241904
RAW = sa.Table(
    "nflverse_player_stats_weekly",
    sa.MetaData(),
    sa.Column("raw_player_stats_id", sa.BigInteger),
    *[sa.Column(name, sa.BigInteger) for name in ("source_id", "ingestion_run_id")],
    *[sa.Column(name, sa.SmallInteger) for name in ("source_partition_season", "season", "week")],
    *[
        sa.Column(name, sa.Text)
        for name in (
            "season_type",
            "source_game_id",
            "source_player_id",
            "source_team",
            "source_record_hash",
        )
    ],
    *[sa.Column(name, sa.Integer) for name in STATS],
    sa.Column("raw_payload", JSONB),
    sa.Column("first_observed_at", sa.DateTime(timezone=True)),
    schema="raw",
)
OBSERVATION = sa.Table(
    "nflverse_player_stats_weekly_observation",
    sa.MetaData(),
    sa.Column("raw_player_stats_id", sa.BigInteger),
    sa.Column("ingestion_run_id", sa.BigInteger),
    sa.Column("observed_at", sa.DateTime(timezone=True)),
    schema="raw",
)
RUN_SOURCE_SQL = sa.text(
    "SELECT source_id FROM meta.ingestion_run "
    "WHERE ingestion_run_id = :run_id AND dataset_name = 'player_stats_weekly' "
    "AND status = 'running'"
)


@dataclass(frozen=True, slots=True)
class PersistenceResult:
    new_versions_inserted: int
    existing_versions_reused: int
    observations_inserted: int


def lock_partition(connection, season):
    connection.execute(
        sa.text("SELECT pg_advisory_xact_lock(:namespace, :season)"),
        dict(namespace=LOCK_NAMESPACE, season=season),
    )


def persist_records(connection, records, *, source_id, ingestion_run_id, batch_size):
    """Caller owns a READ COMMITTED transaction and partition locks acquired before fetch.

    Locks serialize this pipeline's observers; PostgreSQL uniqueness also arbitrates
    inserts by other writers. A separate READ COMMITTED lookup sees committed winners.
    Stronger-isolation serialization failures propagate for whole-run retry.
    """
    if not connection.in_transaction():
        raise ValueError("RAW persistence requires a transaction")
    integer(source_id, "source_id", 1, 9223372036854775807)
    integer(ingestion_run_id, "ingestion_run_id", 1, 9223372036854775807)
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size <= 0:
        raise ValueError("batch_size must be a positive integer")
    run_source = connection.execute(
        RUN_SOURCE_SQL, dict(run_id=ingestion_run_id)
    ).scalar_one_or_none()
    if run_source != source_id:
        raise ValueError("Source does not match running player-stat ingestion run")
    # Validate projected fields against the complete payload and semantic hash.
    seen = set()
    for record in records:
        rebuilt = adapt_player_stats(
            record["raw_payload"],
            source_partition_season=record["source_partition_season"],
            observed_at=record["first_observed_at"],
        )
        if rebuilt != record:
            raise ValueError("RAW projection/payload/hash mismatch")
        if record["source_record_hash"] in seen:
            raise ValueError("Duplicate semantic version in persistence batch")
        seen.add(record["source_record_hash"])
    inserted = observed = 0
    # Bound physical bind count independently of requested logical batch size.
    size = min(batch_size, 1000)
    for start in range(0, len(records), size):
        batch = records[start : start + size]
        values = [dict(r, source_id=source_id, ingestion_run_id=ingestion_run_id) for r in batch]
        new = connection.execute(
            insert(RAW)
            .values(values)
            .on_conflict_do_nothing(
                index_elements=["source_id", "source_partition_season", "source_record_hash"]
            )
            .returning(RAW.c.raw_player_stats_id)
        ).all()
        inserted += len(new)
        versions = (
            connection.execute(
                sa.select(
                    RAW.c.raw_player_stats_id,
                    RAW.c.source_record_hash,
                    RAW.c.source_partition_season,
                ).where(
                    RAW.c.source_id == source_id,
                    RAW.c.source_partition_season.in_(
                        {r["source_partition_season"] for r in batch}
                    ),
                    RAW.c.source_record_hash.in_([r["source_record_hash"] for r in batch]),
                )
            )
            .mappings()
            .all()
        )
        ids = {
            (r["source_partition_season"], r["source_record_hash"]): r["raw_player_stats_id"]
            for r in versions
        }
        if any((r["source_partition_season"], r["source_record_hash"]) not in ids for r in batch):
            raise ValueError(
                "Inserted/conflicting RAW version not visible; retry the entire transaction"
            )
        memberships = [
            dict(
                raw_player_stats_id=ids[(r["source_partition_season"], r["source_record_hash"])],
                ingestion_run_id=ingestion_run_id,
                observed_at=r["first_observed_at"],
            )
            for r in batch
        ]
        observed += len(
            connection.execute(
                insert(OBSERVATION)
                .values(memberships)
                .on_conflict_do_nothing(index_elements=["ingestion_run_id", "raw_player_stats_id"])
                .returning(OBSERVATION.c.raw_player_stats_id)
            ).all()
        )
    return PersistenceResult(inserted, len(records) - inserted, observed)
