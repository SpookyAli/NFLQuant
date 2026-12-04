"""Nested wall/CPU envelopes; hot calls aggregated without payload/event retention."""

import json
import os
import time
from collections import defaultdict
from contextlib import contextmanager

from .catalog import STAGES


class Recorder:
    def __init__(self, output=None, process=None, clock=time.perf_counter, cpu=time.process_time):
        self.output, self.process, self.clock, self.cpu = output, process, clock, cpu
        self.stack, self.metrics = [], {}
        self.populations = {}
        self.sql = defaultdict(
            lambda: dict(calls=0, execute_seconds=0.0, consume_seconds=0.0, rows=0)
        )
        self.batches, self.pending_batch = [], None
        self.heartbeat_seconds = 0.0

    def heartbeat(self):
        if self.output is not None:
            start = self.clock()
            path = self.output / "_heartbeat.json"
            try:
                # Private best-effort snapshot. Parent tolerates a partial read; replacing an
                # open file is not reliable under Windows sharing semantics.
                path.write_text(
                    json.dumps(
                        dict(pid=os.getpid(), active=[f["name"] for f in self.stack if f["coarse"]])
                    ),
                    encoding="utf-8",
                )
            except OSError as exc:
                from .sql import SafetyViolation

                raise SafetyViolation("HEARTBEAT_FAILED") from exc
            self.heartbeat_seconds += self.clock() - start

    def memory(self):
        try:
            return self.process.sample()
        except Exception as exc:
            from .sql import SafetyViolation

            raise SafetyViolation("MEMORY_COUNTER_FAILED") from exc

    @contextmanager
    def stage(self, name, *, coarse=True):
        if coarse and self.output is not None and (self.output / "_cancel").exists():
            from .sql import SafetyViolation

            raise SafetyViolation("CANCELLED")
        entry = self.memory() if coarse and self.process is not None else None
        frame = dict(
            name=name,
            wall=self.clock(),
            cpu=self.cpu(),
            children_wall=0.0,
            children_cpu=0.0,
            coarse=coarse,
        )
        self.stack.append(frame)
        failed = True
        try:
            if coarse:
                self.heartbeat()
            yield
            failed = False
        finally:
            wall, cpu = self.clock() - frame["wall"], self.cpu() - frame["cpu"]
            self.stack.pop()
            if self.stack:
                self.stack[-1]["children_wall"] += wall
                self.stack[-1]["children_cpu"] += cpu
            metric = self.metrics.setdefault(
                name,
                dict(
                    calls=0,
                    failures=0,
                    inclusive_wall_seconds=0.0,
                    exclusive_wall_seconds=0.0,
                    inclusive_cpu_seconds=0.0,
                    exclusive_cpu_seconds=0.0,
                    first_entry_memory=None,
                    last_exit_memory=None,
                ),
            )
            metric["calls"] += 1
            metric["failures"] += int(failed)
            metric["inclusive_wall_seconds"] += wall
            metric["exclusive_wall_seconds"] += max(0.0, wall - frame["children_wall"])
            metric["inclusive_cpu_seconds"] += cpu
            metric["exclusive_cpu_seconds"] += max(0.0, cpu - frame["children_cpu"])
            if entry is not None:
                if metric["first_entry_memory"] is None:
                    metric["first_entry_memory"] = entry
                metric["last_exit_memory"] = self.memory()
            if coarse:
                self.heartbeat()

    def close_batch(self):
        if self.pending_batch is not None:
            batch = self.pending_batch
            batch["wall_seconds"] = self.clock() - batch.pop("start")
            batch["python_and_transaction_seconds"] = max(
                0.0, batch["wall_seconds"] - batch["execute_seconds"] - batch["consume_seconds"]
            )
            self.batches.append(batch)
            self.pending_batch = None

    def stage_report(self):
        sql_totals = {}
        for metric in self.sql.values():
            stage = metric.get("stage", "NOT_MEASURED")
            total = sql_totals.setdefault(
                stage, dict(calls=0, execute_seconds=0.0, consume_seconds=0.0, rows=0)
            )
            for key in total:
                total[key] += metric[key]
        return dict(
            catalog={
                k: dict(
                    name=v[0],
                    boundary=v[1],
                    limitation=v[2],
                    status=v[1] if k in self.metrics else "NOT_MEASURED",
                )
                for k, v in STAGES.items()
            },
            metrics=self.metrics,
            populations=self.populations,
            sql_totals_by_stage=sql_totals,
            heartbeat_seconds=self.heartbeat_seconds,
            accounting="Inclusive timings overlap. Exclusive subtracts measured children only.",
            missing_stage_policy="No calls means NOT_MEASURED, never zero-cost inference.",
            utf8_encode_seconds="NOT_MEASURED; included in existing hash envelopes",
        )


def batch_summary(recorder):
    times = sorted(b["wall_seconds"] for b in recorder.batches if b["rows"])

    def percentile(p):
        if not times:
            return None
        index = (len(times) - 1) * p
        lo, hi = int(index), min(int(index) + 1, len(times) - 1)
        return times[lo] + (times[hi] - times[lo]) * (index - lo)

    nonempty = [b for b in recorder.batches if b["rows"]]
    return dict(
        batches=recorder.batches,
        nonempty_batches=len(nonempty),
        terminal_empty_batch=bool(
            recorder.batches
            and recorder.batches[-1].get("consume_completed") is True
            and recorder.batches[-1]["rows"] == 0
        ),
        latency_seconds=dict(p50=percentile(0.5), p95=percentile(0.95), p99=percentile(0.99)),
        progression=dict(
            first=nonempty[0]["wall_seconds"] if nonempty else None,
            last=nonempty[-1]["wall_seconds"] if nonempty else None,
        ),
        interpretation=(
            "Python remainder includes nested transaction/control/instrumentation overhead."
        ),
    )
