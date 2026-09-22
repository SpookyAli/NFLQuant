"""Review canonical venue-key migration offline."""

import importlib.util
from io import StringIO
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_venue_key_migration_contract() -> None:
    path = (
        Path(__file__).resolve().parents[3]
        / "migrations/versions/"
        / "0017_add_canonical_venue_key.py"
    )

    spec = importlib.util.spec_from_file_location(
        "canonical_venue_key_migration",
        path,
    )

    module = importlib.util.module_from_spec(
        spec
    )

    spec.loader.exec_module(
        module
    )

    assert (
        module.revision
        == "07c9d1e235f6"
    )

    assert (
        module.down_revision
        == "f6b8c0d124e5"
    )

    output = StringIO()

    context = MigrationContext.configure(
        dialect_name="postgresql",
        opts={
            "as_sql": True,
            "output_buffer": output,
        },
    )

    with Operations.context(
        context
    ):
        module.upgrade()
        module.downgrade()

    sql = output.getvalue()

    assert (
        "ADD COLUMN venue_key TEXT"
        in sql
    )

    assert (
        "venue_000010"
        in sql
    )

    assert "DEN00" in sql

    assert (
        "venue_000034"
        in sql
    )

    assert "SAO00" in sql

    assert (
        "ALTER COLUMN venue_key "
        "SET NOT NULL"
        in sql
    )

    assert (
        "uq_venue_venue_key"
        in sql
    )

    assert (
        "ck_venue_venue_key_format"
        in sql
    )

    assert (
        "DROP COLUMN venue_key"
        in sql
    )