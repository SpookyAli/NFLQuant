"""Read-only diagnostic proxies; unchanged accepted statements, no fallback execution."""

import re
from contextlib import contextmanager
from hashlib import sha256

from .artifacts import DiagnosticError


class SafetyViolation(BaseException):
    """Bypass accepted recoverable query handlers; profiling safety failure is fatal."""


def normalized(statement):
    value = " ".join(str(statement).split())
    return re.sub(r"\(__\[POSTCOMPILE_(\w+)\]\)", r":\1", value)


CONTROLS = {
    "SET TRANSACTION READ ONLY": "readonly",
    "SET LOCAL statement_timeout = '15s'": "statement_timeout",
    "SET LOCAL lock_timeout = '2s'": "lock_timeout",
    "SHOW transaction_read_only": "verify_readonly",
    "SHOW transaction_isolation": "verify_isolation",
}
RLS = (
    "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
    "WHERE c.relrowsecurity"
)
IDENTIFIER = r'"(?:[^"]|"")+"|[a-z_][a-z_0-9]*'
FK_COUNT = re.compile(
    rf"SELECT (?P<column>{IDENTIFIER}) AS target_id, count\(\*\) AS matching_rows "
    rf"FROM (?P<schema>{IDENTIFIER})\.(?P<table>{IDENTIFIER}) "
    rf"WHERE (?P=column) IN :ids GROUP BY (?P=column)\Z"
)


class Queries:
    def __init__(self):
        from nfl_quant.core.players.remediation import dependencies, pbp_references, repository
        from nfl_quant.core.players.synchronization import source

        self.known = {}
        self.dynamic = {}
        for name, stage, statement in (
            ("Q_RUN", "S05", source.RUN_SQL),
            ("Q_OBSERVATIONS", "S05", source.ROWS_SQL),
            ("Q_ALL_MAPPINGS", "S07", source.MAPPINGS_SQL),
            ("Q_ALL_PLAYERS", "S07", source.PLAYERS_SQL),
            ("Q_GAMES", "S11", source.GAMES_SQL),
            ("Q_TEAMS", "S11", source.TEAMS_SQL),
            ("Q_ALIASES", "S16", repository.ALIASES),
            ("Q_OWNERS", "S16", repository.PLAYERS),
            ("Q_FK_CATALOG", "S17", dependencies.CATALOG),
            ("Q_PBP_KEYSET", "S19", pbp_references.SCAN_SQL),
        ):
            self.known[normalized(statement)] = (name, stage)
        self.depth = {
            normalized(s): era
            for s, era in zip(source.DEPTH_SQL, ("weekly", "snapshot"), strict=True)
        }
        for index, (table, column, _, _, season) in enumerate(dependencies.RAW_SURFACES):
            statement = f"""
            SELECT count(*) AS matching_rows,
              array_agg(DISTINCT d.{season} ORDER BY d.{season}) AS applicable_seasons,
              count(*) FILTER (WHERE r.status='succeeded' AND r.finished_at IS NOT NULL
                  AND r.source_id=d.source_id AND r.dataset_name=:dataset) AS eligible_evidence_rows
            FROM raw.{table} d LEFT JOIN meta.ingestion_run r USING (ingestion_run_id)
            WHERE d.source_id=:source_id AND d.{column} IN :ids
            """
            self.known[normalized(statement)] = (f"Q_RAW_{index + 1}", "S18")

    def identify(self, statement, parameters, phase):
        sql = normalized(statement)
        if sql in CONTROLS:
            return "Q_" + CONTROLS[sql].upper(), "S04"
        if sql in self.known:
            return self.known[sql]
        if sql in self.depth:
            kind = "direct" if phase == "LOAD" and not parameters["espn_ids"] else "reverse"
            # An empty reverse set still represents the second (reverse) pair of calls.
            if phase != "LOAD":
                kind = "closure"
            return f"Q_DEPTH_{self.depth[sql]}_{kind}", dict(
                direct="S08", reverse="S09", closure="S16"
            )[kind]
        if sql == RLS:
            return "Q_RLS", "S17"
        match = FK_COUNT.fullmatch(sql)
        if match:
            label = "Q_FK_COUNTS_" + sha256(sql.encode("utf-8")).hexdigest()[:12]
            self.dynamic[label] = dict(
                label=label,
                component="S17",
                relations=[match["schema"] + "." + match["table"]],
                pagination="grouped selected roots",
                purpose="FK reference count",
            )
            return label, "S17"
        raise SafetyViolation("UNRECOGNIZED_SQL")

    def inventory(self):
        result = []
        for sql, (name, stage) in sorted(self.known.items(), key=lambda pair: pair[1][0]):
            relations = sorted(set(re.findall(r"(?:FROM|JOIN)\s+([a-z_]+\.[a-z_]+)", sql)))
            result.append(
                dict(
                    label=name,
                    purpose=name.removeprefix("Q_").lower().replace("_", " "),
                    component=stage,
                    relations=relations,
                    pagination="raw_pbp_id keyset, 2000"
                    if name == "Q_PBP_KEYSET"
                    else "accepted query unchanged",
                )
            )
        for era in ("weekly", "snapshot"):
            for kind in ("direct", "reverse", "closure"):
                result.append(
                    dict(
                        label=f"Q_DEPTH_{era}_{kind}",
                        component="source/crosswalk",
                        relations=[f"raw.nflverse_depth_chart_{era}", "meta.ingestion_run"],
                        pagination="none; closure retains accepted 10001 fetch bound",
                    )
                )
        result.extend(
            [
                dict(
                    label="Q_FK_COUNTS",
                    component="dependencies",
                    relations=["catalog-derived quoted FK child"],
                    pagination="grouped selected roots",
                ),
                dict(
                    label="Q_RLS",
                    component="dependencies",
                    relations=["pg_class", "pg_namespace"],
                    pagination="aggregate",
                ),
            ]
        )
        return result + [self.dynamic[key] for key in sorted(self.dynamic)]


class Result:
    def __init__(self, value, connection, label, stage, batch=None, control=None):
        self.value, self.connection, self.label, self.stage = value, connection, label, stage
        self.batch, self.control = batch, control

    def mappings(self):
        self.value = self.value.mappings()
        return self

    def consume(self, method, *args):
        recorder = self.connection.recorder
        metric = recorder.sql[self.label]
        with recorder.stage(self.stage):
            start = recorder.clock()
            try:
                value = getattr(self.value, method)(*args)
            finally:
                duration = recorder.clock() - start
                metric["consume_seconds"] += duration
        count = len(value) if isinstance(value, list) else int(value is not None)
        metric["rows"] += count
        if self.batch is not None:
            self.batch["consume_seconds"] += duration
            self.batch["rows"] += count
            self.batch["consume_completed"] = True
        if self.control:
            if self.control == "verify_readonly" and value == "on":
                self.connection.protection.add("verify_readonly")
            elif self.control == "verify_isolation" and value == "repeatable read":
                self.connection.protection.add("verify_isolation")
            else:
                raise SafetyViolation("PROTECTION_VERIFICATION_FAILED")
        return value

    def all(self):
        return self.consume("all")

    def one(self):
        return self.consume("one")

    def one_or_none(self):
        return self.consume("one_or_none")

    def scalar_one(self):
        return self.consume("scalar_one")

    def fetchmany(self, count):
        return self.consume("fetchmany", count)

    def __iter__(self):
        # The accepted FK counter iterates results. Time only next(), never caller work.
        iterator = iter(self.value)
        recorder = self.connection.recorder
        while True:
            start = recorder.clock()
            try:
                value = next(iterator)
            except StopIteration:
                recorder.sql[self.label]["consume_seconds"] += recorder.clock() - start
                return
            recorder.sql[self.label]["consume_seconds"] += recorder.clock() - start
            recorder.sql[self.label]["rows"] += 1
            yield value


class Connection:
    def __init__(self, value, recorder, queries):
        self.value, self.recorder, self.queries = value, recorder, queries
        self.protection = set()
        self.depth_calls = 0
        self.dialect = value.dialect

    def execution_options(self, **options):
        if options != dict(isolation_level="REPEATABLE READ"):
            raise SafetyViolation("ISOLATION_OPTIONS_REJECTED")
        self.value = self.value.execution_options(**options)
        return self

    @contextmanager
    def begin(self):
        self.protection.clear()
        with self.value.begin():
            yield self

    def begin_nested(self):
        self.ready()
        return self.value.begin_nested()

    def ready(self):
        if self.protection != set(CONTROLS.values()):
            raise SafetyViolation("UNPROTECTED_QUERY")

    def execute(self, statement, parameters=None):
        if self.recorder.output and (self.recorder.output / "_cancel").exists():
            raise SafetyViolation("CANCELLED")
        parameters = parameters or {}
        sql = normalized(statement)
        phase = "LOAD" if any(f["name"] == "LOAD" for f in self.recorder.stack) else "CLOSURE"
        label, stage = self.queries.identify(statement, parameters, phase)
        control = CONTROLS.get(sql)
        if control is None:
            self.ready()
        elif (
            control.startswith("verify")
            and not {"readonly", "statement_timeout", "lock_timeout"} <= self.protection
        ):
            raise SafetyViolation("PROTECTION_ORDER_FAILED")
        if phase == "LOAD" and sql in self.queries.depth:
            self.depth_calls += 1
            kind = "direct" if self.depth_calls <= 2 else "reverse"
            label = f"Q_DEPTH_{self.queries.depth[sql]}_{kind}"
            stage = "S08" if kind == "direct" else "S09"
        batch = None
        if label == "Q_PBP_KEYSET":
            self.recorder.close_batch()
            batch = dict(
                start=self.recorder.clock(),
                rows=0,
                execute_seconds=0.0,
                consume_seconds=0.0,
                execute_completed=False,
                consume_completed=False,
            )
            self.recorder.pending_batch = batch
        metric = self.recorder.sql[label]
        metric["calls"] += 1
        metric["stage"] = stage
        shape = metric.setdefault("max_list_lengths", {})
        for key in ("gsis_ids", "espn_ids", "player_ids", "game_ids", "ids", "fields"):
            if isinstance(parameters.get(key), (list, tuple, set)):
                shape[key] = max(shape.get(key, 0), len(parameters[key]))
        with self.recorder.stage(stage):
            start = self.recorder.clock()
            try:
                value = self.value.execute(statement, parameters)
            except Exception:
                metric["failures"] = metric.get("failures", 0) + 1
                raise
            finally:
                duration = self.recorder.clock() - start
                metric["execute_seconds"] += duration
        if batch is not None:
            batch["execute_seconds"] += duration
            batch["execute_completed"] = True
        if control and not control.startswith("verify"):
            self.protection.add(control)
        return Result(
            value,
            self,
            label,
            stage,
            batch,
            control if control and control.startswith("verify") else None,
        )


class Engine:
    def __init__(self, value, recorder):
        self.value, self.recorder, self.queries = value, recorder, Queries()
        self.verifications = []

    @contextmanager
    def connect(self):
        with self.recorder.stage("S04"):
            value = self.value.connect()
            value = value.__enter__()
        connection = Connection(value, self.recorder, self.queries)
        try:
            yield connection
        finally:
            self.verifications.append(sorted(connection.protection))
            value.__exit__(None, None, None)


def live_engine(recorder):
    # Imports and settings resolution occur exclusively in an explicit live worker.
    from sqlalchemy import event

    from nfl_quant.config.settings import get_settings
    from nfl_quant.db.engine import build_engine

    settings = get_settings()
    if settings.sql_echo:
        raise DiagnosticError("SQL_ECHO_MUST_BE_DISABLED")
    engine = build_engine(settings)
    if engine.dialect.name != "postgresql" or engine.dialect.driver != "psycopg":
        engine.dispose()
        raise DiagnosticError("SESSION_READONLY_DRIVER_UNSUPPORTED")

    @event.listens_for(engine, "before_cursor_execute")
    def reject_mutation(connection, cursor, statement, parameters, context, executemany):
        # Defense in depth: application queries are additionally exact-allowlisted above.
        sql = statement.strip().lower()
        if not sql.startswith(
            (
                "select ",
                "show ",
                "set transaction read only",
                "set local statement_timeout",
                "set local lock_timeout",
                "savepoint ",
                "release savepoint ",
                "rollback to savepoint ",
            )
        ) or any(token in sql for token in ("for update", "advisory", "nextval(", "setval(")):
            raise SafetyViolation("DRIVER_SQL_REJECTED")

    protected = engine.execution_options(
        isolation_level="REPEATABLE READ", postgresql_readonly=True
    )
    return engine, Engine(protected, recorder)
