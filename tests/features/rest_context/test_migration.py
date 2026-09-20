"""Review PostgreSQL DDL offline; never apply a live migration."""

import importlib.util
from io import StringIO
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_rest_migration_contract():
    path = (
        Path(__file__).resolve().parents[3] / "migrations/versions/"
        "0015_create_team_game_rest_context_v1.py"
    )
    spec = importlib.util.spec_from_file_location("rest_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "e5a7b9c013d4"
    assert module.down_revision == "d4f6a8b902c3"
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        module.upgrade()
        module.downgrade()
    sql = output.getvalue()
    assert "CREATE TABLE features.team_game_rest_context" in sql
    assert "PRIMARY KEY (game_id, team_id, feature_version)" in sql
    for field, target in (
        ("game_id", "core.game (game_id)"),
        ("previous_game_id", "core.game (game_id)"),
        ("team_id", "core.team (team_id)"),
        ("opponent_team_id", "core.team (team_id)"),
    ):
        assert f"FOREIGN KEY({field}) REFERENCES {target}" in sql
    assert "previous_game_id BIGINT," in sql
    assert "previous_kickoff_at TIMESTAMP WITH TIME ZONE," in sql
    assert "rest_hours_since_previous_kickoff DOUBLE PRECISION," in sql
    assert "games_in_prior_14_days INTEGER NOT NULL" in sql
    assert "games_in_prior_21_days INTEGER NOT NULL" in sql
    assert "team_id <> opponent_team_id" in sql and "previous_game_id <> game_id" in sql
    assert "rest_hours_since_previous_kickoff > 0" in sql
    assert "short_rest_flag IS NULL" in sql and "extended_rest_flag IS NULL" in sql
    assert "CREATE INDEX ix_rest_team_version_kickoff" in sql
    assert "CREATE INDEX ix_rest_season_version" in sql
    assert "DROP TABLE features.team_game_rest_context" in sql
    assert "DROP TABLE core." not in sql and "raw." not in sql
