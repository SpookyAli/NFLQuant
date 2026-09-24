"""Review Venue & Travel V1 PostgreSQL DDL offline."""

import importlib.util
from io import StringIO
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_venue_travel_migration_contract() -> None:
    path = (
        Path(__file__).resolve().parents[3]
        / "migrations/versions/"
        / "0016_create_venue_travel_context_v1.py"
    )

    spec = importlib.util.spec_from_file_location(
        "venue_travel_migration",
        path,
    )

    module = importlib.util.module_from_spec(
        spec
    )
    spec.loader.exec_module(module)

    assert module.revision == "f6b8c0d124e5"
    assert (
        module.down_revision
        == "e5a7b9c013d4"
    )

    output = StringIO()

    context = MigrationContext.configure(
        dialect_name="postgresql",
        opts={
            "as_sql": True,
            "output_buffer": output,
        },
    )

    with Operations.context(context):
        module.upgrade()
        module.downgrade()

    sql = output.getvalue()

    assert (
        "ADD COLUMN stadium_id TEXT"
        in sql
    )

    assert "CREATE TABLE core.venue" in sql

    assert (
        "CREATE TABLE core.venue_external_id"
        in sql
    )

    assert (
        "CREATE TABLE "
        "core.team_season_venue_anchor"
        in sql
    )

    assert (
        "CREATE TABLE "
        "features.game_venue_context"
        in sql
    )

    assert (
        "CREATE TABLE "
        "features.team_game_travel_context"
        in sql
    )

    assert (
        "PRIMARY KEY "
        "(game_id, feature_version)"
        in sql
    )

    assert (
        "PRIMARY KEY "
        "(game_id, team_id, feature_version)"
        in sql
    )

    assert (
        "distance_from_home_anchor_km "
        "DOUBLE PRECISION NOT NULL"
        in sql
    )

    assert (
        "timezone_shift_from_home_anchor_hours "
        "DOUBLE PRECISION NOT NULL"
        in sql
    )

    assert (
        "absolute_timezone_shift_"
        "from_home_anchor_hours "
        "DOUBLE PRECISION NOT NULL"
        in sql
    )

    assert (
        "DROP TABLE "
        "features.team_game_travel_context"
        in sql
    )

    assert (
        "DROP TABLE "
        "features.game_venue_context"
        in sql
    )

    assert "DROP TABLE core.venue" in sql

    assert "source_observed_at_max" not in sql
    assert "source_schedule_observed_at" not in sql
    assert "source_schedule_hash" not in sql