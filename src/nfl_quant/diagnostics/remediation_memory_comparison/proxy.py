"""Exact initial-depth contracts layered over the unchanged legacy SQL allowlist."""

import math
from contextlib import ExitStack, contextmanager

from psycopg import Cursor, ServerCursor

from nfl_quant.diagnostics.remediation_profiling import sql as legacy
from nfl_quant.diagnostics.remediation_profiling.artifacts import diagnostic_digest

from .contracts import OPTIONS


def stop(code):
    raise legacy.SafetyViolation(code)


def cancelled(recorder):
    if recorder.output is not None and (recorder.output / "_cancel").exists():
        stop("CANCELLED")


class DepthResult(legacy.Result):
    def __init__(self, raw, connection, label, stage, metric):
        super().__init__(raw, connection, label, stage)
        self.raw, self.metric = raw, metric
        cursor = raw.cursor
        metric.update(
            cursor_is_server=isinstance(cursor, ServerCursor),
            cursor_is_client=isinstance(cursor, Cursor) and not isinstance(cursor, ServerCursor),
            cursor_kind=type(cursor).__name__,
            cursor_name_present=bool(getattr(cursor, "name", None)),
            cursor_nonwithhold=getattr(cursor, "withhold", None) is False,
        )
        if connection.arm == "candidate" and not (
            metric["cursor_is_server"]
            and metric["cursor_name_present"]
            and metric["cursor_nonwithhold"]
            and cursor.closed is False
        ):
            metric["failure"] = "CURSOR_UNVERIFIED"
            # Keep actual cursor identity and let frozen source.py own cleanup.

    @property
    def cursor(self):
        return self.raw.cursor

    @property
    def closed(self):
        return self.raw.closed

    def mappings(self):
        try:
            return super().mappings()
        except BaseException:
            self.metric["failure"] = "MAPPING_SETUP_FAILED"
            raise

    def all(self):
        if self.connection.arm != "original":
            self.metric["failure"] = "UNBOUNDED_MATERIALIZATION"
            stop("CANDIDATE_UNBOUNDED_MATERIALIZATION")
        cancelled(self.connection.recorder)
        self.metric["all_calls"] += 1
        observed_cursor = self.raw.cursor
        start = self.connection.recorder.clock()
        try:
            rows = super().all()
        except BaseException:
            self.metric["failure"] = "CONSUMPTION_FAILED"
            raise
        finally:
            self.metric["fetch_seconds"] += self.connection.recorder.clock() - start
        self.metric["rows"] += len(rows)
        self.metric["terminal_exhaustion"] = True
        self.metric["local_closed"] = observed_cursor is None or observed_cursor.closed is True
        if not self.metric["local_closed"]:
            self.metric["failure"] = "BUFFERED_CURSOR_CLOSE_UNVERIFIED"
        return rows

    def fetchmany(self, count):
        if self.connection.arm != "candidate" or type(count) is not int or count != 2000:
            self.metric["failure"] = "FETCH_BOUND_CHANGED"
            stop("FETCH_BOUND_CHANGED")
        try:
            cancelled(self.connection.recorder)
        except BaseException:
            self.metric["failure"] = "CANCELLED"
            raise
        metric = self.metric
        metric["fetch_calls"] += 1
        metric["max_requested"] = max(metric["max_requested"], count)
        start = self.connection.recorder.clock()
        try:
            rows = super().fetchmany(count)
        except BaseException:
            metric["failure"] = "FETCH_FAILED"
            raise
        finally:
            metric["fetch_seconds"] += self.connection.recorder.clock() - start
        if len(rows) > count:
            metric["failure"] = "OVER_BOUND_FETCH"
            stop("OVER_BOUND_FETCH")
        metric["rows"] += len(rows)
        metric["max_returned"] = max(metric["max_returned"], len(rows))
        metric["nonempty_fetches"] += bool(rows)
        key = str(len(rows))
        metric["returned_counts"][key] = metric["returned_counts"].get(key, 0) + 1
        metric["terminal_exhaustion"] = not rows
        return rows

    def close(self):
        # Cleanup remains permitted after cancellation.
        self.metric["result_close_attempts"] += 1
        try:
            self.raw.close()
        except BaseException:
            self.metric["failure"] = "RESULT_CLOSE_FAILED"
            raise
        finally:
            self.metric["local_closed"] = self.raw.closed is True

    def __iter__(self):
        self.metric["failure"] = "UNSUPPORTED_CONSUMPTION"
        stop("UNSUPPORTED_DEPTH_CONSUMPTION")

    def fetchall(self):
        self.metric["failure"] = "UNBOUNDED_MATERIALIZATION"
        stop("UNBOUNDED_DEPTH_CONSUMPTION")

    one = one_or_none = scalar_one = fetchall


class Connection(legacy.Connection):
    def __init__(self, value, recorder, queries, arm, source_id):
        super().__init__(value, recorder, queries)
        self.arm, self.source_id = arm, source_id
        self.depth = []
        self.seed_gsis = self.seed_espn = None
        self.depth_start = self.acquisition_seconds = None

    def execute(self, statement, parameters=None, *, execution_options=None):
        parameters = parameters or {}
        sql = legacy.normalized(statement)
        inside = any(f["name"] == "LOAD" for f in self.recorder.stack)
        initial = inside and sql in self.queries.depth
        if execution_options is not None and not initial:
            stop("OPTIONS_ON_UNRELATED_QUERY")
        if not initial:
            if sql in self.queries.depth and self.depth_calls != 4:
                stop("DEPTH_PHASE_INVALID")
            from nfl_quant.core.players.synchronization import source

            if sql == legacy.normalized(source.GAMES_SQL) and self.depth_start is not None:
                if self.depth_calls != 4:
                    stop("DEPTH_PHASE_INVALID")
                self.acquisition_seconds = self.recorder.clock() - self.depth_start
            return super().execute(statement, parameters)
        cancelled(self.recorder)
        self.ready()
        if self.depth_calls >= 4:
            stop("EXTRA_INITIAL_DEPTH_QUERY")
        era = ("weekly", "snapshot")[self.depth_calls % 2]
        phase = "direct" if self.depth_calls < 2 else "reverse"
        from nfl_quant.core.players.synchronization import source

        if (
            statement is not source.DEPTH_SQL[self.depth_calls % 2]
            or self.queries.depth[sql] != era
        ):
            stop("DEPTH_ORDER_INVALID")
        if (
            set(parameters) != {"source_id", "gsis_ids", "espn_ids"}
            or type(parameters["source_id"]) is not int
            or parameters["source_id"] != self.source_id
            or any(not isinstance(parameters[k], list) for k in ("gsis_ids", "espn_ids"))
        ):
            stop("DEPTH_PARAMETERS_INVALID")
        gsis, espn = (diagnostic_digest(parameters[k]) for k in ("gsis_ids", "espn_ids"))
        if self.depth_calls == 0:
            self.seed_gsis = gsis
        if gsis != self.seed_gsis or (phase == "direct" and parameters["espn_ids"]):
            stop("DEPTH_SEEDS_CHANGED")
        if self.depth_calls == 2:
            self.seed_espn = espn
        if phase == "reverse" and espn != self.seed_espn:
            stop("DEPTH_SEEDS_CHANGED")
        expected = OPTIONS if self.arm == "candidate" else None
        if execution_options != expected or (
            execution_options is not None
            and (
                execution_options["stream_results"] is not True
                or type(execution_options["max_row_buffer"]) is not int
            )
        ):
            stop("DEPTH_OPTIONS_INVALID")
        self.depth_calls += 1
        if self.depth_start is None:
            self.depth_start = self.recorder.clock()
        label, stage = f"Q_DEPTH_{era}_{phase}", "S08" if phase == "direct" else "S09"
        metric = dict(
            arm=self.arm,
            phase=phase,
            era=era,
            logical_queries=1,
            gsis_seed_count=len(parameters["gsis_ids"]),
            espn_seed_count=len(parameters["espn_ids"]),
            gsis_seed_digest=gsis,
            espn_seed_digest=espn,
            execute_seconds=0.0,
            execute_completed=False,
            fetch_calls=0,
            fetch_seconds=0.0,
            max_requested=0,
            max_returned=0,
            returned_counts={},
            nonempty_fetches=0,
            rows=0,
            all_calls=0,
            terminal_exhaustion=False,
            result_close_attempts=0,
            cursor_close_attempts=0,
            local_closed=False,
            failure=None,
        )
        self.depth.append(metric)
        query = self.recorder.sql[label]
        query["calls"] += 1
        query["stage"] = stage
        with self.recorder.stage(stage):
            start = self.recorder.clock()
            try:
                raw = (
                    self.value.execute(statement, parameters, execution_options=execution_options)
                    if execution_options is not None
                    else self.value.execute(statement, parameters)
                )
                metric["execute_completed"] = True
            except BaseException:
                metric["failure"] = "EXECUTION_FAILED"
                raise
            finally:
                metric["execute_seconds"] = self.recorder.clock() - start
                query["execute_seconds"] += metric["execute_seconds"]
        return DepthResult(raw, self, label, stage, metric)


class Engine:
    def __init__(self, value, recorder, arm, source_id):
        self.value, self.recorder, self.arm, self.source_id = value, recorder, arm, source_id
        self.queries, self.verifications, self.connection = legacy.Queries(), [], None

    @contextmanager
    def connect(self):
        with ExitStack() as stack:
            with self.recorder.stage("S04"):
                value = stack.enter_context(self.value.connect())
            connection = Connection(value, self.recorder, self.queries, self.arm, self.source_id)
            self.connection = connection
            try:
                yield connection
            finally:
                self.verifications.append(sorted(connection.protection))

    def depth_report(self):
        return dict(
            queries=self.connection.depth if self.connection else [],
            acquisition_seconds=self.connection.acquisition_seconds if self.connection else None,
            acquisition_boundary=(
                "first depth execute through RAW validation/projection, before GAMES"
            ),
            driver_buffer_bytes="NOT_MEASURED",
            wire_commands="NOT_MEASURED",
            population=dict(
                direct_rows=sum(q["rows"] for q in self.connection.depth[:2])
                if self.connection
                else 0,
                reverse_rows=sum(q["rows"] for q in self.connection.depth[2:])
                if self.connection
                else 0,
                unique_retained_physical_records=self.recorder.populations.get(
                    "unique_retained_physical_depth_records"
                ),
            ),
        )


def retrieval_gate(report, arm):
    """Validate underlying fixed-size counters; malformed metrics never become PASS."""
    try:
        if arm not in ("original", "candidate") or len(report["queries"]) != 4:
            return False
        seconds = report["acquisition_seconds"]
        if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0:
            return False
        integers = (
            "logical_queries",
            "fetch_calls",
            "max_requested",
            "max_returned",
            "nonempty_fetches",
            "rows",
            "all_calls",
            "result_close_attempts",
            "cursor_close_attempts",
            "gsis_seed_count",
            "espn_seed_count",
        )
        fields = {
            "arm",
            "phase",
            "era",
            "execute_seconds",
            "execute_completed",
            "fetch_seconds",
            "returned_counts",
            "terminal_exhaustion",
            "local_closed",
            "failure",
            "cursor_is_server",
            "cursor_is_client",
            "gsis_seed_digest",
            "espn_seed_digest",
            "cursor_kind",
            "cursor_name_present",
            "cursor_nonwithhold",
            *integers,
        }
        for i, row in enumerate(report["queries"]):
            if set(row) != fields or any(type(row[k]) is not int or row[k] < 0 for k in integers):
                return False
            if (
                row["arm"] != arm
                or row["era"] != ("weekly", "snapshot")[i % 2]
                or row["phase"] != ("direct" if i < 2 else "reverse")
                or row["logical_queries"] != 1
                or row["execute_completed"] is not True
                or row["failure"] is not None
                or row["terminal_exhaustion"] is not True
                or row["local_closed"] is not True
            ):
                return False
            if any(
                type(row[k]) not in (int, float) or not math.isfinite(row[k]) or row[k] < 0
                for k in ("execute_seconds", "fetch_seconds")
            ):
                return False
            if arm == "original":
                if (
                    row["all_calls"] != 1
                    or row["fetch_calls"]
                    or row["returned_counts"]
                    or row["cursor_is_server"] is not False
                    or row["cursor_is_client"] is not True
                    or row["cursor_name_present"] is not False
                ):
                    return False
            else:
                if (
                    row["all_calls"]
                    or row["max_requested"] != 2000
                    or row["max_returned"] > 2000
                    or row["cursor_is_server"] is not True
                    or row["cursor_is_client"] is not False
                    or row["cursor_name_present"] is not True
                    or row["cursor_nonwithhold"] is not True
                    or row["result_close_attempts"] != 1
                    or row["cursor_close_attempts"] != 1
                ):
                    return False
                histogram = row["returned_counts"]
                if (
                    not isinstance(histogram, dict)
                    or len(histogram) > 2001
                    or any(
                        not isinstance(k, str)
                        or not k.isdigit()
                        or str(int(k)) != k
                        or not 0 <= int(k) <= 2000
                        or type(v) is not int
                        or v <= 0
                        for k, v in histogram.items()
                    )
                ):
                    return False
                if (
                    sum(histogram.values()) != row["fetch_calls"]
                    or sum(int(k) * v for k, v in histogram.items()) != row["rows"]
                    or histogram.get("0") != 1
                    or sum(v for k, v in histogram.items() if k != "0") != row["nonempty_fetches"]
                    or max(map(int, histogram)) != row["max_returned"]
                ):
                    return False
        seeds = report["queries"]
        for row in seeds:
            for key in ("gsis_seed_digest", "espn_seed_digest"):
                value = row[key]
                if (
                    not isinstance(value, str)
                    or len(value) != 64
                    or any(c not in "0123456789abcdef" for c in value)
                ):
                    return False
        if len({(q["gsis_seed_count"], q["gsis_seed_digest"]) for q in seeds}) != 1:
            return False
        if any(
            q["espn_seed_count"] != 0 or q["espn_seed_digest"] != diagnostic_digest([])
            for q in seeds[:2]
        ):
            return False
        if len({(q["espn_seed_count"], q["espn_seed_digest"]) for q in seeds[2:]}) != 1:
            return False
        return True
    except KeyError, TypeError, ValueError, AttributeError:
        return False
