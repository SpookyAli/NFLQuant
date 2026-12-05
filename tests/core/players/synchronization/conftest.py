"""Synthetic snapshots and SQL-boundary fake using the real existing PlayerStore."""

import copy
import json
import subprocess
import types
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from unittest.mock import Mock

import pytest
from psycopg import ServerCursor
from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg

from nfl_quant.core.players.synchronization import service, source
from nfl_quant.ingestion.nflverse import repository
from nfl_quant.ingestion.nflverse.depth_chart_contract import WEEKLY_FIELDS, adapt_depth_chart
from nfl_quant.ingestion.nflverse.player_stats_contract import STATS, adapt_player_stats

NOW = datetime(2026, 10, 27, tzinfo=UTC)
A, B = "00-0000001", "00-0000002"


def raw(gsis=A, index=1, season=2024, run=53):
    payload = dict(
        player_id=gsis,
        season=season,
        season_type="REG",
        week=index,
        game_id=f"{season}_{index}_A_B",
        team="A",
        player_name="Same Name",
        position="CB",
        **dict.fromkeys(STATS, 0),
    )
    row = adapt_player_stats(payload, source_partition_season=season, observed_at=NOW)
    return dict(
        row,
        raw_player_stats_id=index + season * 100,
        source_id=1,
        ingestion_run_id=run,
        observation_run_id=run,
        observed_at=NOW,
    )


def crosswalk(gsis=A, espn="123", index=1):
    payload = dict.fromkeys(WEEKLY_FIELDS, None)
    payload.update(season=2024, week=1, club_code="A", depth_team=1, gsis_id=gsis, espn_id=espn)
    return dict(
        adapt_depth_chart(payload, source_partition_season=2024, observed_at=NOW),
        source_id=1,
        ingestion_run_id=12,
        raw_depth_chart_id=index,
        era="weekly",
        run_parameters={"seasons": [2024]},
        run_finished_at=NOW,
    )


def data(rows=None):
    rows = [raw()] if rows is None else rows
    runs = []
    for run_id in sorted({r["observation_run_id"] for r in rows}):
        selected = [r for r in rows if r["observation_run_id"] == run_id]
        runs.append(
            dict(
                ingestion_run_id=run_id,
                source_id=1,
                source_code="nflverse",
                dataset_name="player_stats_weekly",
                status="succeeded",
                records_extracted=len(selected),
                started_at=NOW - timedelta(hours=1),
                finished_at=NOW + timedelta(hours=1),
                parameters={"seasons": sorted({r["season"] for r in selected})},
            )
        )
    games = [
        dict(
            external_id=r["source_game_id"],
            game_id=r["raw_player_stats_id"],
            season=r["season"],
            week=r["week"],
            season_phase="regular",
            kickoff_at=NOW,
            home_team_id=1,
            away_team_id=2,
        )
        for r in rows
    ]
    # Unique game lookup rows as in core.game_external_id.
    games = list({g["external_id"]: g for g in games}.values())
    return dict(
        rows=rows,
        runs=runs,
        crosswalk=[],
        players=[],
        mappings=[],
        games=games,
        teams=[dict(external_id="A", team_id=1, valid_from=None, valid_to=None)],
    )


class Result:
    def __init__(self, rows=None, scalar=None):
        self.rows = [] if rows is None else rows
        self.scalar = scalar
        self.position = 0
        self.requests = []
        self.returned = []
        self.closed = False

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def fetchmany(self, count):
        self.requests.append(count)
        batch = self.rows[self.position : self.position + count]
        self.position += len(batch)
        self.returned.append(len(batch))
        return batch

    def close(self):
        self.closed = True

    def one_or_none(self):
        return self.rows[0] if self.rows else None

    def scalar_one_or_none(self):
        return self.scalar

    def scalar_one(self):
        return self.scalar


class DepthResult(Result):
    """Progressive synthetic cursor, never a database connection or buffering proof."""

    def __init__(self, rows, *, streaming=False, **faults):
        super().__init__(rows)
        self.streaming = streaming
        self.faults = faults
        self.full_materializations = 0
        self.server_cursor = Mock(spec=ServerCursor)
        self.server_cursor.name = "synthetic_depth"
        self.server_cursor.withhold = False
        self.server_cursor.closed = False

        def close_cursor():
            if faults.get("cursor_close_error") is not None:
                raise faults["cursor_close_error"]
            self.server_cursor.closed = True

        self.server_cursor.close.side_effect = close_cursor
        self.cursor = self.server_cursor
        if "cursor" in faults:
            self.cursor = faults["cursor"]

    def mappings(self):
        if self.faults.get("mapping_error") is not None:
            raise self.faults["mapping_error"]
        return self

    def all(self):
        self.full_materializations += 1
        if self.streaming:
            raise AssertionError("Streaming depth path cannot materialize all rows")
        return super().all()

    def fetchmany(self, count):
        if len(self.requests) + 1 == self.faults.get("fail_fetch_call", 1):
            if self.faults.get("fetch_error") is not None:
                raise self.faults["fetch_error"]
        batch = super().fetchmany(count)
        if self.faults.get("over_bound"):
            return [None] * (count + 1)
        if not batch and self.cursor is not None:
            # Mimic SQLAlchemy detachment and suppression of an automatic close error.
            try:
                self.cursor.close()
            except Exception:
                pass
            self.cursor = None
        return batch

    def close(self):
        if self.faults.get("result_close_error") is not None:
            raise self.faults["result_close_error"]
        if self.cursor is not None:
            try:
                self.cursor.close()
            except Exception:
                pass
            self.cursor = None
        super().close()


class Engine:
    dialect = PGDialect_psycopg()

    def __init__(self, inputs, source_module=None):
        self.inputs = inputs
        self.source_module = source if source_module is None else source_module
        self.execution_calls = []
        self.depth_results = []
        self.depth_populations = None
        self.depth_faults = {}
        self.audits = []
        self.calls = []
        self.next_player = 1000
        self.fail_attach = None
        self.fail_audit = False
        self.closed = True
        self.readonly = False
        self.locked = False
        self.options = []

    def connect(self):
        return self

    def __enter__(self):
        self.closed = False
        return self

    def __exit__(self, *args):
        self.closed = True

    def execution_options(self, **options):
        self.options.append(options)
        return self

    def dispose(self):
        pass

    @contextmanager
    def begin(self):
        saved = copy.deepcopy((self.inputs, self.audits))
        self.readonly = self.locked = False
        try:
            yield self
        except BaseException:
            self.inputs, self.audits = saved
            raise

    def execute(self, statement, parameters=None, *, execution_options=None):
        source = self.source_module
        params = parameters or {}
        self.execution_calls.append((statement, copy.deepcopy(params), execution_options))
        sql = " ".join(str(statement).split())
        self.calls.append((statement, copy.deepcopy(params)))
        if sql == "SET TRANSACTION READ ONLY":
            self.readonly = True
            return Result()
        if sql == "SELECT pg_advisory_xact_lock(736241901)":
            assert not self.readonly
            self.locked = True
            return Result()
        if statement is source.RUN_SQL:
            return Result(
                [r for r in self.inputs["runs"] if r["ingestion_run_id"] == params["run_id"]]
            )
        if statement is source.ROWS_SQL:
            return Result(
                [r for r in self.inputs["rows"] if r["observation_run_id"] == params["run_id"]]
            )
        if statement is source.MAPPINGS_SQL:
            return Result(copy.deepcopy(self.inputs["mappings"]))
        if statement is source.PLAYERS_SQL:
            return Result([dict(player_id=p) for p in self.inputs["players"]])
        if statement is source.GAMES_SQL:
            return Result(self.inputs["games"])
        if statement is source.TEAMS_SQL:
            return Result(self.inputs["teams"])
        if statement in source.DEPTH_SQL:
            ordinal = sum(sql in source.DEPTH_SQL for sql, _ in self.calls) - 1
            faults = self.depth_faults.get(ordinal, {})
            if faults.get("execute_error") is not None:
                raise faults["execute_error"]
            era = "weekly" if statement is source.DEPTH_SQL[0] else "snapshot"
            rows = (
                self.depth_populations[ordinal]
                if self.depth_populations is not None
                else [
                    r
                    for r in self.inputs["crosswalk"]
                    if r["era"] == era
                    and (r["gsis_id"] in params["gsis_ids"] or r["espn_id"] in params["espn_ids"])
                ]
            )
            result = DepthResult(rows, streaming=execution_options is not None, **faults)
            self.depth_results.append(result)
            return result
        if statement is service.AUDIT_SQL:
            return Result(
                [
                    a
                    for a in self.audits
                    if a["status"] == "succeeded"
                    and all(
                        a["parameters"].get(k) == v for k, v in params.items() if k != "source_id"
                    )
                ]
            )
        if sql.startswith("SELECT player_id FROM core.player_external_id"):
            found = [
                r["player_id"]
                for r in self.inputs["mappings"]
                if r["namespace"] == params["namespace"]
                and r["external_id"] == params["external_id"]
            ]
            return Result(scalar=found[0] if found else None)
        assert not self.readonly and self.locked, (
            "All writes require explicit apply and player lock"
        )
        if sql == "INSERT INTO core.player DEFAULT VALUES RETURNING player_id":
            pid = self.next_player
            self.next_player += 1
            self.inputs["players"].append(pid)
            return Result(scalar=pid)
        if sql.startswith("INSERT INTO core.player_external_id"):
            if params["external_id"] == self.fail_attach:
                raise RuntimeError("Synthetic attach failure")
            existing = [
                r
                for r in self.inputs["mappings"]
                if r["namespace"] == params["namespace"]
                and r["external_id"] == params["external_id"]
            ]
            if not existing:
                self.inputs["mappings"].append(copy.deepcopy(params))
            return Result()
        if statement is repository.CREATE_INGESTION_RUN_SQL:
            run_id = len(self.audits) + 100
            self.audits.append(
                dict(
                    ingestion_run_id=run_id,
                    source_id=params["source_id"],
                    parameters=json.loads(params["parameters"]),
                    status="running",
                )
            )
            return Result(scalar=run_id)
        if statement is service.AUDIT_PARAMETERS_SQL:
            self.audits[-1]["parameters"] = json.loads(params["parameters"])
            return Result()
        if statement is repository.MARK_SUCCEEDED_SQL:
            if self.fail_audit:
                raise RuntimeError("Synthetic audit failure")
            self.audits[-1].update(status="succeeded", finished_at=NOW)
            return Result()
        raise AssertionError(f"Unexpected SQL: {sql}")


@pytest.fixture
def engine():
    return Engine(data())


def selected(engine):
    return [
        dict(season=s, ingestion_run_id=r["ingestion_run_id"])
        for r in engine.inputs["runs"]
        for s in r["parameters"]["seasons"]
    ]


def plan_for(engine, candidate_ids=None):
    return service.preflight(
        engine, source_id=1, selections=selected(engine), candidate_ids=candidate_ids
    )


def approval_for(plan):
    from nfl_quant.core.players.synchronization.plan import APPROVAL

    return dict(
        contract_version=APPROVAL,
        plan_fingerprint=plan["plan_fingerprint"],
        source_id=1,
        selections=plan["selections"],
        review_id="SYNTHETIC-TEST-ONLY",
        decisions=[
            dict(
                gsis_id=c["gsis_id"],
                decision="approve",
                action=c["proposed_action"],
                player_id=c["player_id"],
                evidence_basis="Synthetic explicit per-identity review",
                acknowledge_espn_duplicate_risk=True,
            )
            for c in plan["candidates"]
        ],
    )


@pytest.fixture(scope="session")
def original_source():
    """Execute checksum-bound, unchanged Git source in a separate module namespace."""
    baseline = "5237d85045a4138764ed06fc67b3eaa6aa67ca26"
    path = "src/nfl_quant/core/players/synchronization/source.py"
    blob = subprocess.check_output(["git", "show", f"{baseline}:{path}"])
    assert sha256(blob).hexdigest() == (
        "b143b823d8d9455c83c2e984ec6e8d21fa66db330c92ac578feaf9ff44fce9d9"
    )
    module = types.ModuleType("accepted_original_depth_source")
    module.__file__ = f"{baseline}:{path}"
    exec(compile(blob, module.__file__, "exec"), module.__dict__)
    return module
