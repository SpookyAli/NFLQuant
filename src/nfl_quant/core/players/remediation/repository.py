"""Bounded read-only canonical and trusted source queries."""

from sqlalchemy import String, bindparam, text

from nfl_quant.core.players.synchronization.source import DEPTH_SQL, run_seasons
from nfl_quant.ingestion.nflverse.depth_chart_contract import adapt_depth_chart
from nfl_quant.ingestion.nflverse.player_stats_contract import aware

from .contracts import DiscoveryError, require

ALIASES = text("""
SELECT player_external_id, player_id, namespace, external_id, created_at
FROM core.player_external_id
WHERE (namespace = 'gsis' AND external_id IN :gsis_ids)
   OR (namespace = 'espn' AND external_id IN :espn_ids)
   OR player_id IN :player_ids
ORDER BY player_external_id
""").bindparams(
    bindparam("gsis_ids", type_=String(), expanding=True),
    bindparam("espn_ids", type_=String(), expanding=True),
    bindparam("player_ids", expanding=True),
)
PLAYERS = text(
    "SELECT player_id, created_at FROM core.player WHERE player_id IN :player_ids "
    "ORDER BY player_id"
).bindparams(bindparam("player_ids", expanding=True))
MAX_QUERY_RECORDS = 10000


def bounded(connection, statement, params):
    result = connection.execute(statement, params).mappings()
    rows = result.fetchmany(MAX_QUERY_RECORDS + 1)
    if len(rows) > MAX_QUERY_RECORDS:
        raise DiscoveryError("CROSSWALK_SCOPE_INCOMPLETE")
    return [dict(r) for r in rows]


def aliases(connection, ids, players):
    return bounded(
        connection,
        ALIASES,
        dict(
            gsis_ids=sorted(ids["gsis"]), espn_ids=sorted(ids["espn"]), player_ids=sorted(players)
        ),
    )


def depth_records(connection, source_id, ids):
    records = []
    for statement in DEPTH_SQL:
        rows = bounded(
            connection,
            statement,
            dict(source_id=source_id, gsis_ids=sorted(ids["gsis"]), espn_ids=sorted(ids["espn"])),
        )
        for row in rows:
            require(
                row["source_partition_season"] in run_seasons(row["run_parameters"]),
                "SOURCE_INTEGRITY_FAILURE",
            )
            aware(row["run_finished_at"])
            rebuilt = adapt_depth_chart(
                row["raw_payload"],
                source_partition_season=row["source_partition_season"],
                observed_at=row["observed_at"],
            )
            require(
                all(row[k] == rebuilt[k] for k in ("source_record_hash", "gsis_id", "espn_id")),
                "SOURCE_INTEGRITY_FAILURE",
            )
            records.append(
                {
                    k: row[k]
                    for k in (
                        "era",
                        "raw_depth_chart_id",
                        "ingestion_run_id",
                        "source_partition_season",
                        "source_record_hash",
                        "gsis_id",
                        "espn_id",
                        "observed_at",
                        "run_finished_at",
                    )
                }
            )
    return records
