import importlib.util
import io
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from nfl_quant.features.team_game_pregame_context.definitions import FIELDS, KEY


def migration():
    path = Path(__file__).resolve().parents[3] / (
        "migrations/versions/0019_create_team_game_pregame_context_v1.py"
    )
    spec = importlib.util.spec_from_file_location("context_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert "nfl_quant" not in path.read_text()
    return module


def test_offline_upgrade_and_downgrade():
    module = migration()
    assert module.revision == "29d1f30457b8" and module.down_revision == "18c0e2f346a7"
    output = io.StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        module.upgrade()
        module.downgrade()
    sql = output.getvalue()
    assert "CREATE TABLE features.team_game_pregame_context" in sql
    assert "PRIMARY KEY (game_id, team_id, feature_version)" in sql
    assert "DROP TABLE features.team_game_pregame_context" in sql
    assert "ALTER TABLE" not in sql
    assert "week_aligned_backfill" in sql
    assert "'Infinity'::double precision" in sql


def test_frozen_fields_types_and_nullability(monkeypatch):
    module = migration()
    captured = {}

    def create_table(name, *items, **kwargs):
        captured["columns"] = {c.name: c for c in items if isinstance(c, sa.Column)}
        captured["keys"] = next(c for c in items if isinstance(c, sa.PrimaryKeyConstraint))

    monkeypatch.setattr(module.op, "create_table", create_table)
    monkeypatch.setattr(module.op, "create_index", lambda *args, **kwargs: None)
    module.upgrade()
    columns = captured["columns"]
    assert tuple(columns) == (*FIELDS, "created_at", "updated_at")
    assert tuple(captured["keys"]._pending_colargs) == KEY
    for name in (
        "qb1_player_id",
        "qb1_prior_team_games",
        "listed_player_count",
        "rest_hours_since_previous_kickoff",
        "short_rest_flag",
        "extended_rest_flag",
    ):
        assert columns[name].nullable
    for name in (
        "team_qb1_changes_season_prior",
        "games_in_prior_14_days",
        "distance_from_home_anchor_km",
    ):
        assert not columns[name].nullable
    assert isinstance(columns["short_rest_flag"].type, sa.Boolean)
    assert isinstance(columns["qb1_changed_from_previous_game"].type, sa.SmallInteger)
    assert isinstance(columns["distance_from_home_anchor_km"].type, sa.Double)
    assert len([c for c in columns.values() if c.foreign_keys]) == 6
