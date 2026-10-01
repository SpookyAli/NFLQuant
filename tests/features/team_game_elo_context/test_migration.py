"""Compile PostgreSQL migration DDL offline; never connect to PostgreSQL."""

import importlib.util
from io import StringIO
from pathlib import Path

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[3]


def test_migration_contract():
    path = ROOT / "migrations/versions/0020_create_team_game_elo_context_v1.py"
    spec = importlib.util.spec_from_file_location("elo_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "3ae72b90c614"
    assert module.down_revision == "29d1f30457b8"
    config = Config()
    config.set_main_option("script_location", str(ROOT / "migrations"))
    scripts = ScriptDirectory.from_config(config)
    revisions = list(scripts.walk_revisions())
    assert sum(r.revision == module.revision for r in revisions) == 1
    stored_revision = scripts.get_revision(module.revision)
    assert stored_revision.revision == "3ae72b90c614"
    assert stored_revision.down_revision == "29d1f30457b8"
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        module.upgrade()
        module.downgrade()
    sql = output.getvalue()
    columns = {
        "game_id": "BIGINT NOT NULL",
        "team_id": "BIGINT NOT NULL",
        "opponent_team_id": "BIGINT NOT NULL",
        "season": "SMALLINT NOT NULL",
        "season_phase": "TEXT NOT NULL",
        "week": "SMALLINT",
        "target_kickoff_at": "TIMESTAMP WITH TIME ZONE NOT NULL",
        "is_home": "BOOLEAN NOT NULL",
        "neutral_site": "BOOLEAN NOT NULL",
        "feature_version": "VARCHAR(32) NOT NULL",
        "pregame_elo_rating": "DOUBLE PRECISION NOT NULL",
        "games_prior": "INTEGER NOT NULL",
        "season_games_prior": "INTEGER NOT NULL",
        "source_fingerprint": "VARCHAR(64) NOT NULL",
        "created_at": "TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL",
        "updated_at": "TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL",
    }
    for name, kind in columns.items():
        assert f"{name} {kind}," in sql
    assert "PRIMARY KEY (game_id, team_id, feature_version)" in sql
    for field, target in (("game_id", "game"), ("team_id", "team"), ("opponent_team_id", "team")):
        assert f"FOREIGN KEY({field}) REFERENCES core.{target} ({target}_id)" in sql
    for check in (
        "team_id <> opponent_team_id",
        "season >= 2018",
        "season_phase IN ('regular', 'postseason')",
        "week IS NULL OR week >= 0",
        "pregame_elo_rating > '-Infinity'::double precision",
        "pregame_elo_rating < 'Infinity'::double precision",
        "games_prior >= 0",
        "season_games_prior >= 0",
        "season_games_prior <= games_prior",
    ):
        assert check in sql
    assert sql.count("CREATE TABLE ") == sql.count("DROP TABLE ") == 1
    assert sql.count("CREATE INDEX ") == sql.count("DROP INDEX ") == 2
    assert "ALTER TABLE" not in sql
    assert "CREATE TABLE features.team_game_elo_context" in sql
    assert "DROP TABLE features.team_game_elo_context" in sql
    for name, fields in (
        ("ix_elo_context_season_version", "season, feature_version"),
        ("ix_elo_context_team_version_kickoff", "team_id, feature_version, target_kickoff_at"),
    ):
        assert f"CREATE INDEX {name} ON features.team_game_elo_context ({fields})" in sql
        assert f"DROP INDEX features.{name}" in sql
