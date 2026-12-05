"""Synthetic local evidence and a fail-closed SQL-boundary connection."""

import copy
import importlib.util
import json
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

import pytest
from sqlalchemy.dialects import postgresql

from nfl_quant.core.players.remediation import dependencies, repository
from nfl_quant.core.players.remediation.contracts import MANIFEST, SURFACES, digest

_spec = importlib.util.spec_from_file_location(
    "synchronization_fixtures", Path(__file__).parents[1] / "synchronization/conftest.py"
)
_fixtures = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_fixtures)
NOW, A, B = _fixtures.NOW, _fixtures.A, _fixtures.B
Engine, Result = _fixtures.Engine, _fixtures.Result
crosswalk, data, raw = _fixtures.crosswalk, _fixtures.data, _fixtures.raw

__all__ = ["A", "B", "NOW", "crosswalk", "data", "raw"]


class Rows(Result):
    def __iter__(self):
        return iter(self.rows)

    def fetchmany(self, count):
        return super().fetchmany(count)

    def one(self):
        assert len(self.rows) == 1
        return self.rows[0]


class UnsafeOperation(BaseException):
    """Test tripwire cannot be swallowed as a recoverable dependency query error."""


def fk(table="player_game_stats_version", schema="core", target="player", column="player_id"):
    return dict(
        referencing_schema=schema,
        referencing_table=table,
        referencing_columns=[column],
        referenced_schema="core",
        referenced_table=target,
        referenced_columns=["player_id" if target == "player" else "player_external_id"],
        constraint_name=f"fk_{table}_{column}",
        constraint_definition=f"FK {table} {column}",
        constraint_validated=True,
    )


class ReadEngine(Engine):
    dialect = postgresql.psycopg.dialect()

    def __init__(self, inputs=None):
        super().__init__(data() if inputs is None else inputs)
        self.catalog = [fk("player_external_id")] + [
            fk(
                t,
                s,
                column=("qb1_player_id" if "qb" in t or "pregame_context" in t else "player_id"),
            )
            for s, t in sorted(dependencies.FUNCTIONAL)
        ]
        self.counts = {}
        self.fail = None
        self.protected = False

    @contextmanager
    def begin_nested(self):
        yield self

    def execute(self, statement, parameters=None, *, execution_options=None):
        sql = " ".join(str(statement).split())
        params = parameters or {}
        if not sql.startswith(("SELECT", "SET", "SHOW")) or any(
            t in sql.lower() for t in ("for update", "advisory", "nextval", "resolve_player")
        ):
            raise UnsafeOperation(sql)
        if sql.startswith("SET LOCAL"):
            self.calls.append((statement, params))
            return Rows()
        if sql.startswith("SHOW"):
            self.calls.append((statement, params))
            assert self.readonly and self.options[-1] == dict(isolation_level="REPEATABLE READ")
            if sql.endswith("transaction_isolation"):
                self.protected = True
            return Rows(scalar="on" if sql.endswith("transaction_read_only") else "repeatable read")
        if not sql.startswith("SET"):
            assert self.protected, "Business query before read-only protections verified"
        if self.fail and self.fail in sql:
            raise RuntimeError("SECRET connection details")
        if statement is repository.ALIASES:
            rows = [
                r
                for r in self.inputs["mappings"]
                if r["player_id"] in params["player_ids"]
                or r["external_id"] in params.get(r["namespace"] + "_ids", [])
            ]
        elif statement is repository.PLAYERS:
            rows = [
                dict(player_id=p, created_at=NOW)
                for p in self.inputs["players"]
                if p in params["player_ids"]
            ]
        elif statement is dependencies.CATALOG:
            rows = copy.deepcopy(self.catalog)
        elif "c.relrowsecurity" in sql:
            self.calls.append((statement, params))
            return Rows(scalar=0)
        elif "AS eligible_evidence_rows" in sql:
            rows = [dict(matching_rows=0, applicable_seasons=[], eligible_evidence_rows=0)]
        elif "AS target_id" in sql:
            rows = [dict(target_id=i, matching_rows=self.counts.get(i, 0)) for i in params["ids"]]
        else:
            result = super().execute(statement, parameters, execution_options=execution_options)
            if execution_options is not None:
                return result
            return Rows(result.rows, result.scalar)
        self.calls.append((statement, copy.deepcopy(params)))
        return Rows(rows)


def alias(namespace, external_id, player_id=7, index=1):
    return dict(
        player_external_id=index,
        namespace=namespace,
        external_id=external_id,
        player_id=player_id,
        created_at=NOW,
    )


def make_manifest(
    tmp_path, records=None, claim_type="GSIS_ESPN_PAIR", category="E4", media="application/json"
):
    records = [dict(gsis_id=A, espn_id="123")] if records is None else records
    if media == "application/json":
        content = json.dumps(records).encode()
        locator = "/0"
    else:
        content = b"gsis_id,espn_id\n00-0000001,123\n"
        locator = 1
    artifact = tmp_path / "evidence.dat"
    artifact.write_bytes(content)
    ref = dict(
        artifact_id="fixture",
        record_locator=locator,
        selected_fields=records[0],
        record_fingerprint=digest(records[0]),
    )
    manifest = dict(
        contract_version=MANIFEST,
        review_reference="SYNTHETIC-REVIEW",
        artifacts=[
            dict(
                artifact_id="fixture",
                evidence_category=category,
                provider="synthetic",
                source_locator="https://example.invalid/fixture",
                retrieved_at_utc=NOW.isoformat(),
                relative_path=artifact.name,
                sha256=sha256(content).hexdigest(),
                media_type=media,
            )
        ],
        claims=[
            dict(
                claim_id="claim",
                claim_type=claim_type,
                applicable_identifiers=dict(gsis=[A], espn=["123"]),
                evidence_refs=[ref],
                review_reference="SYNTHETIC-REVIEW",
                review_status="reviewed",
                limitations=[],
            )
        ],
        dependency_review=[
            dict(
                surface=s,
                scope="synthetic fixture only",
                review_reference="fixture",
                status="not_applicable",
                limitations=[],
            )
            for s in sorted(SURFACES)
        ],
    )
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))
    return path, manifest


def save(path, manifest):
    path.write_text(json.dumps(manifest))


@pytest.fixture
def evidence_path(tmp_path):
    return make_manifest(tmp_path)[0]


@pytest.fixture
def engine():
    return ReadEngine()
