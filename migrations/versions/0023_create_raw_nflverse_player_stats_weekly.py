"""Immutable weekly player-stat content versions and snapshot membership.

Revision ID: 7d93fa0524b1
Revises: 6c82e9a413f0
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "7d93fa0524b1"
down_revision = "6c82e9a413f0"
branch_labels = None
depends_on = None

TABLE = "nflverse_player_stats_weekly"
OBSERVATION = "nflverse_player_stats_weekly_observation"


def upgrade():
    op.create_table(
        TABLE,
        sa.Column("raw_player_stats_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("source_id", sa.BigInteger(), nullable=False),
        sa.Column("ingestion_run_id", sa.BigInteger(), nullable=False),
        sa.Column("source_partition_season", sa.SmallInteger(), nullable=False),
        sa.Column("season", sa.SmallInteger(), nullable=False),
        sa.Column("season_type", sa.Text(), nullable=False),
        sa.Column("week", sa.SmallInteger(), nullable=False),
        sa.Column("source_game_id", sa.Text(), nullable=False),
        sa.Column("source_player_id", sa.Text(), nullable=True),
        sa.Column("source_team", sa.Text(), nullable=False),
        *[
            sa.Column(name, sa.Integer(), nullable=False)
            for name in (
                "targets",
                "receptions",
                "receiving_yards",
                "receiving_tds",
                "carries",
                "rushing_yards",
                "rushing_tds",
            )
        ],
        sa.Column("raw_payload", postgresql.JSONB(), nullable=False),
        sa.Column("source_record_hash", sa.String(64), nullable=False),
        sa.Column("first_observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.PrimaryKeyConstraint("raw_player_stats_id", name="pk_player_stats_weekly"),
        sa.ForeignKeyConstraint(
            ["source_id"], ["meta.source.source_id"], name="fk_player_stats_source"
        ),
        sa.ForeignKeyConstraint(
            ["ingestion_run_id"],
            ["meta.ingestion_run.ingestion_run_id"],
            name="fk_player_stats_ingestion_run",
        ),
        sa.UniqueConstraint(
            "source_id",
            "source_partition_season",
            "source_record_hash",
            name="uq_player_stats_content_version",
        ),
        sa.CheckConstraint(
            "season >= 1920 AND season = source_partition_season AND week > 0",
            name="ck_player_stats_season_week",
        ),
        *[
            sa.CheckConstraint(f"length(btrim({name})) > 0", name=f"ck_player_stats_{name}")
            for name in ("season_type", "source_game_id", "source_team")
        ],
        sa.CheckConstraint(
            "source_player_id IS NULL OR length(btrim(source_player_id)) > 0",
            name="ck_player_stats_player_id",
        ),
        sa.CheckConstraint(
            "targets >= 0 AND receptions >= 0 AND receiving_tds >= 0 "
            "AND carries >= 0 AND rushing_tds >= 0",
            name="ck_player_stats_counts",
        ),
        sa.CheckConstraint("source_record_hash ~ '^[0-9a-f]{64}$'", name="ck_player_stats_hash"),
        sa.CheckConstraint("jsonb_typeof(raw_payload) = 'object'", name="ck_player_stats_payload"),
        schema="raw",
    )
    for suffix, columns in (
        ("season_week", ["season", "week"]),
        ("game", ["source_game_id"]),
        ("player", ["source_player_id"]),
        ("run", ["ingestion_run_id"]),
    ):
        op.create_index(f"ix_player_stats_{suffix}", TABLE, columns, schema="raw")
    op.create_table(
        OBSERVATION,
        sa.Column(
            "raw_player_stats_observation_id", sa.BigInteger(), sa.Identity(), nullable=False
        ),
        sa.Column("raw_player_stats_id", sa.BigInteger(), nullable=False),
        sa.Column("ingestion_run_id", sa.BigInteger(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "raw_player_stats_observation_id", name="pk_player_stats_observation"
        ),
        sa.ForeignKeyConstraint(
            ["raw_player_stats_id"],
            [f"raw.{TABLE}.raw_player_stats_id"],
            name="fk_player_stats_observation_version",
        ),
        sa.ForeignKeyConstraint(
            ["ingestion_run_id"],
            ["meta.ingestion_run.ingestion_run_id"],
            name="fk_player_stats_observation_run",
        ),
        sa.UniqueConstraint(
            "ingestion_run_id", "raw_player_stats_id", name="uq_player_stats_observation"
        ),
        schema="raw",
    )
    op.create_index(
        "ix_player_stats_observation_history",
        OBSERVATION,
        ["raw_player_stats_id", "observed_at"],
        schema="raw",
    )


def downgrade():
    op.drop_index("ix_player_stats_observation_history", table_name=OBSERVATION, schema="raw")
    op.drop_table(OBSERVATION, schema="raw")
    for suffix in ("run", "player", "game", "season_week"):
        op.drop_index(f"ix_player_stats_{suffix}", table_name=TABLE, schema="raw")
    op.drop_table(TABLE, schema="raw")
