"""Compile the canonical PostgreSQL migration offline, without a live database."""

import importlib.util
from io import StringIO
from pathlib import Path

import sqlalchemy as sa
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[3]


def migration():
    path = ROOT / "migrations/versions/0022_create_prospective_prediction_ledger_v1.py"
    spec = importlib.util.spec_from_file_location("ledger_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_chain_and_postgres_schema_contract():
    module = migration()
    config = Config()
    config.set_main_option("script_location", str(ROOT / "migrations"))
    scripts = ScriptDirectory.from_config(config)
    assert module.revision in {r.revision for r in scripts.iterate_revisions("heads", "base")}
    assert module.down_revision == "4bf83ca1d725"
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        module.upgrade()
        module.downgrade()
    sql = " ".join(output.getvalue().split())
    assert "CREATE SCHEMA predictions" in sql
    assert "CREATE TABLE predictions.prospective_prediction_ledger" in sql
    assert "PRIMARY KEY (publication_key)" in sql
    assert "FOREIGN KEY(game_id) REFERENCES core.game (game_id)" in sql
    assert "published_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL" in sql
    for field in ("kickoff_at", "information_cutoff_at", "prediction_generated_at"):
        assert f"{field} TIMESTAMP WITH TIME ZONE NOT NULL" in sql
    for field in (
        "model_name",
        "model_version",
        "feature_set_version",
        "target_name",
        "training_fingerprint",
        "target_fingerprint",
        "generator",
        "schema_version",
    ):
        assert f"{field} TEXT NOT NULL" in sql
    assert "predicted_value DOUBLE PRECISION NOT NULL" in sql
    assert "information_cutoff_at < kickoff_at" in sql
    assert "information_cutoff_at <= prediction_generated_at" in sql
    assert "prediction_generated_at <= kickoff_at" in sql
    assert "DROP TABLE predictions.prospective_prediction_ledger" in sql
    assert "DROP SCHEMA predictions" in sql
    assert "UPDATE " not in sql


def test_migration_defines_all_domain_fields_and_required_unique_key(monkeypatch):
    module = migration()
    captured = []

    class Recorder:
        def execute(self, statement):
            pass

        def create_table(self, name, *parts, **kwargs):
            captured.append(sa.Table(name, sa.MetaData(), *parts, **kwargs))

    monkeypatch.setattr(module, "op", Recorder())
    module.upgrade()
    (table,) = captured
    from nfl_quant.predictions.prospective_ledger.repository import _PAYLOAD_FIELDS

    assert set(table.c.keys()) == set(_PAYLOAD_FIELDS) | {"publication_key", "published_at"}
    assert table.schema == "predictions"
    assert [column.name for column in table.primary_key.columns] == ["publication_key"]
    assert all(not column.nullable for column in table.c)
    assert table.c.published_at.server_default.arg.text == "CURRENT_TIMESTAMP"
