"""create raw nflverse pbp

Revision ID: 947fc4bd6264
Revises: a0c417fb7cb9
Create Date: 2026-09-18 19:34:08.478915

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '947fc4bd6264'
down_revision: str | Sequence[str] | None = 'a0c417fb7cb9'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the raw NFLverse play-by-play ingestion table."""

    op.create_table(
        "nflverse_pbp",
        sa.Column(
            "raw_pbp_id",
            sa.BigInteger(),
            sa.Identity(),
            nullable=False,
        ),
        sa.Column(
            "ingestion_run_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "source_game_id",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "source_play_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "source_drive",
            sa.Integer(),
            nullable=True,
        ),
        sa.Column(
            "old_game_id",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "season",
            sa.SmallInteger(),
            nullable=False,
        ),
        sa.Column(
            "season_type",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "week",
            sa.SmallInteger(),
            nullable=False,
        ),
        sa.Column(
            "home_team",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "away_team",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "posteam",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "defteam",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "qtr",
            sa.SmallInteger(),
            nullable=True,
        ),
        sa.Column(
            "down",
            sa.SmallInteger(),
            nullable=True,
        ),
        sa.Column(
            "game_clock",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "ydstogo",
            sa.Double(),
            nullable=True,
        ),
        sa.Column(
            "yardline_100",
            sa.Double(),
            nullable=True,
        ),
        sa.Column(
            "description",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "play_type",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "yards_gained",
            sa.Double(),
            nullable=True,
        ),
        sa.Column(
            "shotgun",
            sa.SmallInteger(),
            nullable=True,
        ),
        sa.Column(
            "no_huddle",
            sa.SmallInteger(),
            nullable=True,
        ),
        sa.Column(
            "qb_dropback",
            sa.SmallInteger(),
            nullable=True,
        ),
        sa.Column(
            "qb_scramble",
            sa.SmallInteger(),
            nullable=True,
        ),
        sa.Column(
            "pass_length",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "pass_location",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "air_yards",
            sa.Double(),
            nullable=True,
        ),
        sa.Column(
            "yards_after_catch",
            sa.Double(),
            nullable=True,
        ),
        sa.Column(
            "run_location",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "run_gap",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "score_differential",
            sa.Double(),
            nullable=True,
        ),
        sa.Column(
            "ep",
            sa.Double(),
            nullable=True,
        ),
        sa.Column(
            "epa",
            sa.Double(),
            nullable=True,
        ),
        sa.Column(
            "wp",
            sa.Double(),
            nullable=True,
        ),
        sa.Column(
            "wpa",
            sa.Double(),
            nullable=True,
        ),
        sa.Column(
            "observed_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "source_record_hash",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column(
            "raw_payload",
            postgresql.JSONB(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source_play_id >= 0",
            name="ck_nflverse_pbp_source_play_id",
        ),
        sa.CheckConstraint(
            "season >= 1999",
            name="ck_nflverse_pbp_season",
        ),
        sa.CheckConstraint(
            "week >= 0",
            name="ck_nflverse_pbp_week",
        ),
        sa.ForeignKeyConstraint(
            ["ingestion_run_id"],
            ["meta.ingestion_run.ingestion_run_id"],
            name="fk_nflverse_pbp_ingestion_run",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["meta.source.source_id"],
            name="fk_nflverse_pbp_source",
        ),
        sa.PrimaryKeyConstraint(
            "raw_pbp_id",
            name="pk_nflverse_pbp",
        ),
        sa.UniqueConstraint(
            "source_id",
            "source_game_id",
            "source_play_id",
            "source_record_hash",
            name="uq_nflverse_pbp_source_game_play_hash",
        ),
        schema="raw",
    )

    op.create_index(
        "ix_nflverse_pbp_source_game",
        "nflverse_pbp",
        [
            "source_id",
            "source_game_id",
        ],
        unique=False,
        schema="raw",
    )

    op.create_index(
        "ix_nflverse_pbp_season_week",
        "nflverse_pbp",
        [
            "season",
            "week",
        ],
        unique=False,
        schema="raw",
    )

    op.create_index(
        "ix_nflverse_pbp_ingestion_run_id",
        "nflverse_pbp",
        ["ingestion_run_id"],
        unique=False,
        schema="raw",
    )

    op.create_index(
        "ix_nflverse_pbp_observed_at",
        "nflverse_pbp",
        ["observed_at"],
        unique=False,
        schema="raw",
    )


def downgrade() -> None:
    """Drop the raw NFLverse play-by-play ingestion table."""

    op.drop_index(
        "ix_nflverse_pbp_observed_at",
        table_name="nflverse_pbp",
        schema="raw",
    )

    op.drop_index(
        "ix_nflverse_pbp_ingestion_run_id",
        table_name="nflverse_pbp",
        schema="raw",
    )

    op.drop_index(
        "ix_nflverse_pbp_season_week",
        table_name="nflverse_pbp",
        schema="raw",
    )

    op.drop_index(
        "ix_nflverse_pbp_source_game",
        table_name="nflverse_pbp",
        schema="raw",
    )

    op.drop_table(
        "nflverse_pbp",
        schema="raw",
    )