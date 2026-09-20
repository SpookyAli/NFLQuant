"""Compile upgrade and downgrade to PostgreSQL SQL without connecting."""

import importlib.util
from io import StringIO
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations

from nfl_quant.features.team_game_availability.definitions import PREDICTORS
from nfl_quant.ingestion.nflverse.injury_contract import SOURCE_FIELDS


def test_migration_contract_and_safe_downgrade():
    path = (
        Path(__file__).resolve().parents[3] / "migrations/versions/"
        "0014_create_availability_injuries_v1.py"
    )
    spec = importlib.util.spec_from_file_location("availability_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "d4f6a8b902c3"
    assert module.down_revision == "c9e3f5a701b2"
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        module.upgrade()
        module.downgrade()
    sql = output.getvalue()
    for table in (
        "raw.nflverse_injury_report",
        "features.player_game_availability",
        "features.team_game_availability",
    ):
        assert f"CREATE TABLE {table}" in sql
    for field in SOURCE_FIELDS:
        assert f"{field} " in sql
    assert "UNIQUE (source_partition_season, source_record_hash)" in sql
    assert "PRIMARY KEY (game_id, team_id, player_id, feature_version)" in sql
    assert "PRIMARY KEY (game_id, team_id, feature_version)" in sql
    for target in (
        "core.game (game_id)",
        "core.team (team_id)",
        "core.player (player_id)",
        "meta.source (source_id)",
        "meta.ingestion_run (ingestion_run_id)",
    ):
        assert "REFERENCES " + target in sql
    assert "REFERENCES raw.nflverse_injury_report" in sql
    for field in ("date_modified", "source_modified_at", "source_first_observed_at"):
        assert f"{field} TIMESTAMP WITH TIME ZONE," in sql
    for field in PREDICTORS:
        assert f"{field} INTEGER," in sql
        assert f"{field} IS NULL" in sql
        assert f"{field} >= 0" in sql
    assert "source_modified_at < target_kickoff_at" in sql
    assert (
        sql.index("DROP TABLE features.team_game_availability")
        < sql.index("DROP TABLE features.player_game_availability")
        < sql.index("DROP TABLE raw.")
    )
    assert "DROP TABLE core." not in sql
    assert "DROP SCHEMA" not in sql
