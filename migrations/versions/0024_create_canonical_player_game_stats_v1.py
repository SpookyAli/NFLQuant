"""Canonical statistical versions, pinned publications, provenance and explicit activation.

Revision ID: 8ea40b1635c2
Revises: 7d93fa0524b1
"""

import sqlalchemy as sa
from alembic import op

revision = "8ea40b1635c2"
down_revision = "7d93fa0524b1"
branch_labels = None
depends_on = None

VERSION = "player_game_stats_version"
PUBLICATION = "player_game_stats_publication"
MEMBER = "player_game_stats_publication_member"
ISSUE = "player_game_stats_publication_issue"
ACTIVE = "player_game_stats_active_publication"
STATS = (
    "targets",
    "receptions",
    "receiving_yards",
    "receiving_tds",
    "carries",
    "rushing_yards",
    "rushing_tds",
)
COUNTS = (
    "source_row_count",
    "published_member_count",
    "accepted_anonymous_count",
    "blocking_issue_count",
)
ISSUE_CODES = (
    "ANONYMOUS_PLAYER",
    "UNMAPPED_PLAYER",
    "UNMAPPED_GAME",
    "UNMAPPED_TEAM",
    "AMBIGUOUS_IDENTITY",
    "GAME_TEAM_MISMATCH",
    "SEASON_PHASE_MISMATCH",
    "DUPLICATE_CANONICAL_GRAIN",
    "SOURCE_MEMBERSHIP_MISMATCH",
)


def bigint(name, identity=False):
    return sa.Column(name, sa.BigInteger(), *([sa.Identity()] if identity else []), nullable=False)


def clock(name):
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("CURRENT_TIMESTAMP"),
    )


def hash_column(name):
    return sa.Column(name, sa.String(64), nullable=False)


def hash_check(column, name):
    return sa.CheckConstraint(f"{column} ~ '^[0-9a-f]{{64}}$'", name=name)


def text_column(name):
    return sa.Column(name, sa.Text(), nullable=False)


def fk(columns, targets, name):
    return sa.ForeignKeyConstraint(columns, targets, name=name)


def provenance_constraints(prefix):
    return (
        fk(
            ["publication_id", "source_ingestion_run_id"],
            [f"core.{PUBLICATION}.publication_id", f"core.{PUBLICATION}.source_ingestion_run_id"],
            f"fk_pgs_{prefix}_publication_run",
        ),
        fk(
            ["source_ingestion_run_id", "raw_player_stats_id"],
            [
                "raw.nflverse_player_stats_weekly_observation.ingestion_run_id",
                "raw.nflverse_player_stats_weekly_observation.raw_player_stats_id",
            ],
            f"fk_pgs_{prefix}_observation",
        ),
    )


def upgrade():
    op.create_table(
        VERSION,
        bigint("player_game_stats_version_id", True),
        bigint("game_id"),
        bigint("player_id"),
        bigint("team_id"),
        text_column("contract_version"),
        *[sa.Column(name, sa.Integer(), nullable=False) for name in STATS],
        hash_column("canonical_fingerprint"),
        clock("created_at"),
        sa.PrimaryKeyConstraint("player_game_stats_version_id", name="pk_pgs_version"),
        fk(["game_id"], ["core.game.game_id"], "fk_pgs_version_game"),
        fk(["player_id"], ["core.player.player_id"], "fk_pgs_version_player"),
        fk(["team_id"], ["core.team.team_id"], "fk_pgs_version_team"),
        sa.UniqueConstraint(
            "game_id",
            "player_id",
            "contract_version",
            "canonical_fingerprint",
            name="uq_pgs_version_content",
        ),
        sa.UniqueConstraint(
            "player_game_stats_version_id",
            "game_id",
            "player_id",
            "team_id",
            name="uq_pgs_version_identity",
        ),
        sa.CheckConstraint(
            "contract_version = 'player_game_stats_v1'", name="ck_pgs_version_contract"
        ),
        sa.CheckConstraint(
            "targets >= 0 AND receptions >= 0 AND receiving_tds >= 0 "
            "AND carries >= 0 AND rushing_tds >= 0",
            name="ck_pgs_version_counts",
        ),
        hash_check("canonical_fingerprint", "ck_pgs_version_hash"),
        schema="core",
    )
    op.create_index("ix_pgs_version_player", VERSION, ["player_id"], schema="core")
    op.create_index("ix_pgs_version_team", VERSION, ["team_id"], schema="core")

    op.create_table(
        PUBLICATION,
        bigint("publication_id", True),
        bigint("source_id"),
        sa.Column("season", sa.SmallInteger(), nullable=False),
        bigint("source_ingestion_run_id"),
        text_column("contract_version"),
        text_column("resolver_version"),
        hash_column("resolution_fingerprint"),
        hash_column("input_fingerprint"),
        text_column("status"),
        *[bigint(name) for name in COUNTS],
        sa.Column("source_game_count", sa.Integer(), nullable=False),
        clock("created_at"),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("publication_id", name="pk_pgs_publication"),
        fk(["source_id"], ["meta.source.source_id"], "fk_pgs_publication_source"),
        fk(
            ["source_ingestion_run_id"],
            ["meta.ingestion_run.ingestion_run_id"],
            "fk_pgs_publication_source_run",
        ),
        sa.UniqueConstraint(
            "source_id",
            "season",
            "source_ingestion_run_id",
            "contract_version",
            "resolver_version",
            "resolution_fingerprint",
            "input_fingerprint",
            name="uq_pgs_publication_logical",
        ),
        sa.UniqueConstraint(
            "publication_id", "source_ingestion_run_id", name="uq_pgs_publication_run"
        ),
        sa.UniqueConstraint(
            "publication_id", "source_id", "season", "status", name="uq_pgs_publication_activation"
        ),
        sa.CheckConstraint("season >= 1920", name="ck_pgs_publication_season"),
        sa.CheckConstraint(
            "contract_version = 'player_game_stats_v1'", name="ck_pgs_publication_contract"
        ),
        sa.CheckConstraint(
            "length(btrim(resolver_version)) > 0", name="ck_pgs_publication_resolver"
        ),
        hash_check("resolution_fingerprint", "ck_pgs_publication_resolution_hash"),
        hash_check("input_fingerprint", "ck_pgs_publication_input_hash"),
        sa.CheckConstraint(
            "status IN ('draft', 'validated', 'rejected')", name="ck_pgs_publication_status"
        ),
        sa.CheckConstraint(
            " AND ".join(f"{name} >= 0" for name in (*COUNTS, "source_game_count")),
            name="ck_pgs_publication_counts",
        ),
        sa.CheckConstraint(
            "status <> 'validated' OR (source_row_count = published_member_count "
            "+ accepted_anonymous_count AND blocking_issue_count = 0 AND validated_at IS NOT NULL)",
            name="ck_pgs_publication_validated",
        ),
        schema="core",
    )
    op.create_index(
        "ix_pgs_publication_run", PUBLICATION, ["source_ingestion_run_id"], schema="core"
    )

    op.create_table(
        MEMBER,
        bigint("publication_id"),
        bigint("source_ingestion_run_id"),
        bigint("game_id"),
        bigint("player_id"),
        bigint("team_id"),
        bigint("player_game_stats_version_id"),
        bigint("raw_player_stats_id"),
        sa.PrimaryKeyConstraint("publication_id", "game_id", "player_id", name="pk_pgs_member"),
        *provenance_constraints("member"),
        fk(
            ["player_game_stats_version_id", "game_id", "player_id", "team_id"],
            [
                f"core.{VERSION}.{name}"
                for name in ("player_game_stats_version_id", "game_id", "player_id", "team_id")
            ],
            "fk_pgs_member_version_identity",
        ),
        schema="core",
    )
    op.create_index(
        "ix_pgs_member_version", MEMBER, ["player_game_stats_version_id"], schema="core"
    )
    op.create_index(
        "ix_pgs_member_observation",
        MEMBER,
        ["source_ingestion_run_id", "raw_player_stats_id"],
        schema="core",
    )

    op.create_table(
        ISSUE,
        bigint("publication_issue_id", True),
        bigint("publication_id"),
        bigint("source_ingestion_run_id"),
        bigint("raw_player_stats_id"),
        text_column("issue_code"),
        text_column("source_game_id"),
        sa.Column("source_player_id", sa.Text(), nullable=True),
        sa.Column("source_season", sa.SmallInteger(), nullable=False),
        sa.Column("source_week", sa.SmallInteger(), nullable=False),
        text_column("resolution_status"),
        clock("created_at"),
        sa.PrimaryKeyConstraint("publication_issue_id", name="pk_pgs_issue"),
        sa.UniqueConstraint(
            "publication_id", "raw_player_stats_id", "issue_code", name="uq_pgs_issue"
        ),
        *provenance_constraints("issue"),
        sa.CheckConstraint(
            "issue_code IN (" + ", ".join(repr(code) for code in ISSUE_CODES) + ")",
            name="ck_pgs_issue_code",
        ),
        sa.CheckConstraint(
            "resolution_status IN ('unresolved', 'accepted_anonymous', 'resolved')",
            name="ck_pgs_issue_resolution",
        ),
        sa.CheckConstraint(
            "resolution_status <> 'accepted_anonymous' OR "
            "(issue_code = 'ANONYMOUS_PLAYER' AND source_player_id IS NULL)",
            name="ck_pgs_issue_anonymous",
        ),
        sa.CheckConstraint("length(btrim(source_game_id)) > 0", name="ck_pgs_issue_game_id"),
        sa.CheckConstraint(
            "source_player_id IS NULL OR length(btrim(source_player_id)) > 0",
            name="ck_pgs_issue_player_id",
        ),
        sa.CheckConstraint("source_season >= 1920 AND source_week > 0", name="ck_pgs_issue_period"),
        schema="core",
    )
    op.create_index(
        "ix_pgs_issue_observation",
        ISSUE,
        ["source_ingestion_run_id", "raw_player_stats_id"],
        schema="core",
    )

    op.create_table(
        ACTIVE,
        bigint("source_id"),
        sa.Column("season", sa.SmallInteger(), nullable=False),
        bigint("publication_id"),
        clock("activated_at"),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'validated'")),
        sa.PrimaryKeyConstraint("source_id", "season", name="pk_pgs_active"),
        sa.CheckConstraint("status = 'validated'", name="ck_pgs_active_validated"),
        sa.CheckConstraint("season >= 1920", name="ck_pgs_active_season"),
        fk(
            ["publication_id", "source_id", "season", "status"],
            [
                f"core.{PUBLICATION}.{name}"
                for name in ("publication_id", "source_id", "season", "status")
            ],
            "fk_pgs_active_validated_publication",
        ),
        schema="core",
    )
    op.create_index("ix_pgs_active_publication", ACTIVE, ["publication_id"], schema="core")


def downgrade():
    op.drop_index("ix_pgs_active_publication", table_name=ACTIVE, schema="core")
    op.drop_table(ACTIVE, schema="core")
    op.drop_index("ix_pgs_issue_observation", table_name=ISSUE, schema="core")
    op.drop_table(ISSUE, schema="core")
    op.drop_index("ix_pgs_member_observation", table_name=MEMBER, schema="core")
    op.drop_index("ix_pgs_member_version", table_name=MEMBER, schema="core")
    op.drop_table(MEMBER, schema="core")
    op.drop_index("ix_pgs_publication_run", table_name=PUBLICATION, schema="core")
    op.drop_table(PUBLICATION, schema="core")
    op.drop_index("ix_pgs_version_team", table_name=VERSION, schema="core")
    op.drop_index("ix_pgs_version_player", table_name=VERSION, schema="core")
    op.drop_table(VERSION, schema="core")
