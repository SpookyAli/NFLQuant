"""Offline PostgreSQL DDL and relational metadata; no claim of live DB enforcement."""

import importlib.util
from io import StringIO
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[2]


def migration():
    spec = importlib.util.spec_from_file_location(
        "pgs_migration", ROOT / "migrations/versions/0024_create_canonical_player_game_stats_v1.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def captured(monkeypatch):
    module = migration()
    tables, indexes = {}, []
    metadata = sa.MetaData()

    class Recorder:
        def create_table(self, name, *parts, **kwargs):
            tables[name] = sa.Table(name, metadata, *parts, **kwargs)

        def create_index(self, name, table, columns, **kwargs):
            indexes.append((name, table, tuple(columns), kwargs))

    monkeypatch.setattr(module, "op", Recorder())
    module.upgrade()
    return module, tables, indexes


def unique_keys(table):
    return {
        tuple(c.columns.keys())
        for c in table.constraints
        if isinstance(c, (sa.UniqueConstraint, sa.PrimaryKeyConstraint))
    }


def checks(table):
    return " ".join(str(c.sqltext) for c in table.constraints if isinstance(c, sa.CheckConstraint))


def foreign_keys(table):
    return {
        tuple(c.column_keys): tuple(e.target_fullname for e in c.elements)
        for c in table.foreign_key_constraints
    }


def test_ancestry_single_head():
    module = migration()
    scripts = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini")))
    assert module.down_revision == "7d93fa0524b1"
    assert len(scripts.get_heads()) == 1
    assert module.revision in {
        revision.revision for revision in scripts.iterate_revisions("heads", "base")
    }


def test_upgrade_downgrade_order_and_scope():
    module = migration()
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        module.upgrade()
        upgrade = output.getvalue()
        output.seek(0)
        output.truncate(0)
        module.downgrade()
    downgrade = output.getvalue()
    tables = [module.VERSION, module.PUBLICATION, module.MEMBER, module.ISSUE, module.ACTIVE]
    assert upgrade.count("CREATE TABLE ") == 5
    assert downgrade.count("DROP TABLE ") == 5
    assert [upgrade.index(f"CREATE TABLE core.{name} (") for name in tables] == sorted(
        upgrade.index(f"CREATE TABLE core.{name} (") for name in tables
    )
    drops = [downgrade.index(f"DROP TABLE core.{name};") for name in reversed(tables)]
    assert drops == sorted(drops)
    assert not any(
        term in upgrade.upper()
        for term in (
            "ALTER TABLE",
            "CREATE SCHEMA",
            "DROP ",
            "INSERT ",
            "UPDATE ",
            "DELETE ",
            "CASCADE",
        )
    )
    assert not any(term in downgrade.upper() for term in ("CASCADE", "DROP SCHEMA", "ALTER TABLE"))
    assert (
        "REFERENCES raw.nflverse_player_stats_weekly_observation "
        "(ingestion_run_id, raw_player_stats_id)" in " ".join(upgrade.split())
    )


def test_tables_columns_clocks_and_named_objects(captured):
    module, tables, indexes = captured
    assert set(tables) == {
        module.VERSION,
        module.PUBLICATION,
        module.MEMBER,
        module.ISSUE,
        module.ACTIVE,
    }
    for table in tables.values():
        assert table.schema == "core"
        for constraint in table.constraints:
            assert constraint.name and len(constraint.name) <= 63
        for column in table.c:
            assert column.nullable == (
                (table.name, column.name)
                in {(module.PUBLICATION, "validated_at"), (module.ISSUE, "source_player_id")}
            )
            if column.name.endswith("_at"):
                assert isinstance(column.type, sa.DateTime) and column.type.timezone
                if column.name != "validated_at":
                    assert column.server_default.arg.text == "CURRENT_TIMESTAMP"
            if column.name.endswith("_id") and column.name not in {
                "source_player_id",
                "source_game_id",
            }:
                assert isinstance(column.type, sa.BigInteger)
    for table, name in (
        (module.VERSION, "player_game_stats_version_id"),
        (module.PUBLICATION, "publication_id"),
        (module.ISSUE, "publication_issue_id"),
    ):
        assert tables[table].c[name].identity is not None
    assert all(kwargs["schema"] == "core" for _, _, _, kwargs in indexes)
    assert all(len(name) <= 63 for name, _, _, _ in indexes)
    assert "observed_at" not in tables[module.MEMBER].c


def test_version_stats_and_fingerprint(captured):
    module, tables, _ = captured
    table = tables[module.VERSION]
    for name in module.STATS:
        assert isinstance(table.c[name].type, sa.Integer)
    sql = checks(table)
    for name in ("targets", "receptions", "receiving_tds", "carries", "rushing_tds"):
        assert f"{name} >= 0" in sql
    assert "receiving_yards" not in sql and "rushing_yards" not in sql
    assert "targets >= receptions" not in sql and "receiving_tds <= receptions" not in sql
    assert "canonical_fingerprint ~ '^[0-9a-f]{64}$'" in sql
    assert isinstance(table.c.canonical_fingerprint.type, sa.String)
    assert table.c.canonical_fingerprint.type.length == 64
    assert ("game_id", "player_id", "contract_version", "canonical_fingerprint") in unique_keys(
        table
    )
    assert ("player_game_stats_version_id", "game_id", "player_id", "team_id") in unique_keys(table)
    assert foreign_keys(table)[("player_id",)] == ("core.player.player_id",)
    assert foreign_keys(table)[("game_id",)] == ("core.game.game_id",)
    assert foreign_keys(table)[("team_id",)] == ("core.team.team_id",)


def test_publication_identity_validation_and_counts(captured):
    module, tables, _ = captured
    table = tables[module.PUBLICATION]
    assert (
        "source_id",
        "season",
        "source_ingestion_run_id",
        "contract_version",
        "resolver_version",
        "resolution_fingerprint",
        "input_fingerprint",
    ) in unique_keys(table)
    assert ("publication_id", "source_ingestion_run_id") in unique_keys(table)
    sql = checks(table)
    for name in (*module.COUNTS, "source_game_count"):
        assert f"{name} >= 0" in sql
    assert "status IN ('draft', 'validated', 'rejected')" in sql
    assert "source_row_count = published_member_count + accepted_anonymous_count" in sql
    assert "blocking_issue_count = 0" in sql and "validated_at IS NOT NULL" in sql
    for name in ("resolution_fingerprint", "input_fingerprint"):
        assert f"{name} ~ '^[0-9a-f]{{64}}$'" in sql
    assert foreign_keys(table)[("source_ingestion_run_id",)] == (
        "meta.ingestion_run.ingestion_run_id",
    )
    assert isinstance(table.c.season.type, sa.SmallInteger)


@pytest.mark.parametrize(
    "name", ["player_game_stats_publication_member", "player_game_stats_publication_issue"]
)
def test_composite_provenance(captured, name):
    module, tables, _ = captured
    fks = foreign_keys(tables[name])
    assert fks[("publication_id", "source_ingestion_run_id")] == (
        f"core.{module.PUBLICATION}.publication_id",
        f"core.{module.PUBLICATION}.source_ingestion_run_id",
    )
    assert fks[("source_ingestion_run_id", "raw_player_stats_id")] == (
        "raw.nflverse_player_stats_weekly_observation.ingestion_run_id",
        "raw.nflverse_player_stats_weekly_observation.raw_player_stats_id",
    )
    assert all(
        fk.ondelete is None and fk.onupdate is None for fk in tables[name].foreign_key_constraints
    )


def test_member_grain_and_version_identity(captured):
    module, tables, _ = captured
    table = tables[module.MEMBER]
    assert ("publication_id", "game_id", "player_id") in unique_keys(table)
    columns = ("player_game_stats_version_id", "game_id", "player_id", "team_id")
    assert foreign_keys(table)[columns] == tuple(
        f"core.{module.VERSION}.{name}" for name in columns
    )


def test_issues_anonymous_vocabulary(captured):
    module, tables, _ = captured
    table = tables[module.ISSUE]
    assert ("publication_id", "raw_player_stats_id", "issue_code") in unique_keys(table)
    assert table.c.source_player_id.nullable
    sql = checks(table)
    assert set(module.ISSUE_CODES) == {
        "ANONYMOUS_PLAYER",
        "UNMAPPED_PLAYER",
        "UNMAPPED_GAME",
        "UNMAPPED_TEAM",
        "AMBIGUOUS_IDENTITY",
        "GAME_TEAM_MISMATCH",
        "SEASON_PHASE_MISMATCH",
        "DUPLICATE_CANONICAL_GRAIN",
        "SOURCE_MEMBERSHIP_MISMATCH",
    }
    assert all(f"'{code}'" in sql for code in module.ISSUE_CODES)
    assert (
        "resolution_status <> 'accepted_anonymous' OR "
        "(issue_code = 'ANONYMOUS_PLAYER' AND source_player_id IS NULL)" in sql
    )
    assert "source_season >= 1920 AND source_week > 0" in sql


def test_active_pointer_only_validated_matching_source_season(captured):
    module, tables, _ = captured
    table = tables[module.ACTIVE]
    assert tuple(table.primary_key.columns.keys()) == ("source_id", "season")
    assert table.c.status.server_default.arg.text == "'validated'"
    assert "status = 'validated'" in checks(table)
    columns = ("publication_id", "source_id", "season", "status")
    assert columns in unique_keys(tables[module.PUBLICATION])
    assert foreign_keys(table)[columns] == tuple(
        f"core.{module.PUBLICATION}.{name}" for name in columns
    )
    # Only status defaults; publication identity/selection is always explicit.
    assert table.c.publication_id.server_default is None
    assert table.c.publication_id.default is None


def test_indexes_support_fk_lookups_without_duplicate_unique_indexes(captured):
    module, tables, indexes = captured
    assert len(indexes) == 7
    for _, name, columns, _ in indexes:
        assert columns not in unique_keys(tables[name])
    for table in (module.MEMBER, module.ISSUE):
        assert any(
            name == table and columns == ("source_ingestion_run_id", "raw_player_stats_id")
            for _, name, columns, _ in indexes
        )
