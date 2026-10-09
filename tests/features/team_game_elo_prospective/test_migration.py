"""Compile the complete prospective migration offline without a database connection."""

import importlib.util
from io import StringIO
from pathlib import Path

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[3]


def test_migration_contract():
    path = ROOT / "migrations/versions/0021_create_team_game_elo_prospective_v1.py"
    spec = importlib.util.spec_from_file_location("prospective_elo_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.revision == "4bf83ca1d725"
    assert migration.down_revision == "3ae72b90c614"
    assert migration.branch_labels is None
    assert migration.depends_on is None
    config = Config()
    config.set_main_option("script_location", str(ROOT / "migrations"))
    scripts = ScriptDirectory.from_config(config)
    assert sum(r.revision == migration.revision for r in scripts.walk_revisions()) == 1
    assert migration.revision in {
        item.revision for item in scripts.iterate_revisions("heads", "base")
    }
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        migration.upgrade()
        migration.downgrade()
    sql = output.getvalue()
    statements = [" ".join(part.split()) for part in sql.split(";") if part.strip()]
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
    checks = {
        "opponent": "team_id <> opponent_team_id",
        "season": "season >= 2018",
        "phase": "season_phase IN ('regular', 'postseason')",
        "week": "week IS NULL OR week >= 0",
        "finite_rating": "pregame_elo_rating > '-Infinity'::double precision AND "
        "pregame_elo_rating < 'Infinity'::double precision",
        "games_prior": "games_prior >= 0",
        "season_games_prior": "season_games_prior >= 0",
        "nested_counts": "season_games_prior <= games_prior",
    }
    expected_parts = [f"{name} {kind}" for name, kind in columns.items()]
    expected_parts.append("PRIMARY KEY (game_id, team_id, feature_version)")
    expected_parts.extend(
        f"CONSTRAINT ck_elo_prospective_{name} CHECK ({check})" for name, check in checks.items()
    )
    expected_parts.extend(
        [
            "FOREIGN KEY(game_id) REFERENCES core.game (game_id)",
            "FOREIGN KEY(team_id) REFERENCES core.team (team_id)",
            "FOREIGN KEY(opponent_team_id) REFERENCES core.team (team_id)",
        ]
    )
    assert statements == [
        "CREATE TABLE features.team_game_elo_prospective ( " + ", ".join(expected_parts) + " )",
        "CREATE INDEX ix_elo_prospective_season_version ON "
        "features.team_game_elo_prospective (season, feature_version)",
        "CREATE INDEX ix_elo_prospective_team_version_kickoff ON "
        "features.team_game_elo_prospective (team_id, feature_version, target_kickoff_at)",
        "DROP INDEX features.ix_elo_prospective_team_version_kickoff",
        "DROP INDEX features.ix_elo_prospective_season_version",
        "DROP TABLE features.team_game_elo_prospective",
    ]
    assert sql.count("CREATE TABLE ") == sql.count("DROP TABLE ") == 1
    assert sql.count("CREATE INDEX ") == sql.count("DROP INDEX ") == 2
    assert "team_game_elo_context" not in sql
    assert "ALTER TABLE" not in sql
