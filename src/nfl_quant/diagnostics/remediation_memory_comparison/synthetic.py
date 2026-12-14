"""Bounded offline fixtures; the production loader/discovery remain the actual algorithms."""

from unittest.mock import Mock

from psycopg import Cursor, ServerCursor
from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg

from nfl_quant.diagnostics.remediation_profiling import synthetic as legacy
from nfl_quant.diagnostics.remediation_profiling.sql import SafetyViolation, normalized


class Rows:
    def __init__(
        self, rows, *, mapping_error=None, fetch_error=None, close_error=None, server=True
    ):
        self.rows, self.position = rows, 0
        self.mapping_error, self.fetch_error, self.close_error = (
            mapping_error,
            fetch_error,
            close_error,
        )
        self.closed = False
        self.cursor = Mock(spec=ServerCursor if server else Cursor)
        self.cursor.name = "SYNTHETIC_NOT_POSTGRESQL" if server else None
        self.cursor.withhold = self.cursor.closed = False
        self.observed = self.cursor

        def close():
            if self.close_error is not None:
                raise self.close_error
            self.observed.closed = True

        self.observed.close.side_effect = close

    def mappings(self):
        if self.mapping_error is not None:
            raise self.mapping_error
        return self

    def all(self):
        rows = self.rows[self.position :]
        self.position = len(self.rows)
        self.observed.close()
        self.cursor = None
        return rows

    def fetchmany(self, count):
        if self.fetch_error is not None and self.position:
            raise self.fetch_error
        rows = self.rows[self.position : self.position + count]
        self.position += len(rows)
        if not rows:
            try:
                self.observed.close()
            except Exception:
                pass
            self.cursor = None
        return rows

    def close(self):
        if self.cursor is not None:
            self.cursor.close()
        self.closed = True


class Engine(legacy.SyntheticEngine):
    dialect = PGDialect_psycopg()

    def __init__(self, count=0, espn=None):
        super().__init__()
        from nfl_quant.ingestion.nflverse.depth_chart_contract import (
            SNAPSHOT_FIELDS,
            adapt_depth_chart,
        )

        self.depth = []
        for i in range(count):
            payload = dict.fromkeys(SNAPSHOT_FIELDS)
            payload.update(
                team="A",
                dt="2030-01-01T00:00:00Z",
                gsis_id=legacy.GSIS,
                espn_id=espn,
                pos_rank=i + 1,
            )
            self.depth.append(
                dict(
                    adapt_depth_chart(
                        payload, source_partition_season=2030, observed_at=legacy.NOW
                    ),
                    source_id=99,
                    ingestion_run_id=9003,
                    raw_depth_chart_id=3 * i + 1,
                    era="snapshot",
                    run_parameters=dict(seasons=[2030]),
                    run_finished_at=legacy.NOW,
                )
            )

    def execute(self, statement, parameters=None, *, execution_options=None):
        from nfl_quant.core.players.synchronization import source

        params = parameters or {}
        if normalized(statement) in {normalized(s) for s in source.DEPTH_SQL}:
            era = (
                "weekly" if normalized(statement) == normalized(source.DEPTH_SQL[0]) else "snapshot"
            )
            return Rows(
                [
                    r
                    for r in self.depth
                    if r["era"] == era
                    and (r["gsis_id"] in params["gsis_ids"] or r["espn_id"] in params["espn_ids"])
                ],
                server=execution_options is not None,
            )
        if execution_options is not None:
            raise SafetyViolation("SYNTHETIC_OPTIONS_ON_UNRELATED_QUERY")
        return super().execute(statement, parameters)
