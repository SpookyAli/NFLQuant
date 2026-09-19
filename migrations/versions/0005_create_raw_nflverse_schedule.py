"""create raw nflverse schedule

Revision ID: 06559bac6438
Revises: 3a620b7353b1
Create Date: 2026-09-18 16:07:17.794129

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '06559bac6438'
down_revision: str | Sequence[str] | None = '3a620b7353b1'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the raw NFLverse schedule ingestion table."""

    op.create_table(
        "nflverse_schedule",
        sa.Column(
            "raw_schedule_id",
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
            "season",
            sa.SmallInteger(),
            nullable=True,
        ),
        sa.Column(
            "game_type",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "week",
            sa.SmallInteger(),
            nullable=True,
        ),
        sa.Column(
            "gameday",
            sa.Date(),
            nullable=True,
        ),
        sa.Column(
            "gametime",
            sa.Time(),
            nullable=True,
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
            "home_score",
            sa.SmallInteger(),
            nullable=True,
        ),
        sa.Column(
            "away_score",
            sa.SmallInteger(),
            nullable=True,
        ),
        sa.Column(
            "stadium",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "location",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "roof",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "surface",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "temperature",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
        ),
        sa.Column(
            "wind",
            sa.Numeric(precision=6, scale=2),
            nullable=True,
        ),
        sa.Column(
            "spread_line",
            sa.Numeric(precision=7, scale=2),
            nullable=True,
        ),
        sa.Column(
            "total_line",
            sa.Numeric(precision=7, scale=2),
            nullable=True,
        ),
        sa.Column(
            "source_updated_at",
            sa.DateTime(timezone=True),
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
            "home_score IS NULL OR home_score >= 0",
            name="ck_nflverse_schedule_home_score",
        ),
        sa.CheckConstraint(
            "away_score IS NULL OR away_score >= 0",
            name="ck_nflverse_schedule_away_score",
        ),
        sa.CheckConstraint(
            "week IS NULL OR week >= 0",
            name="ck_nflverse_schedule_week",
        ),
        sa.ForeignKeyConstraint(
            ["ingestion_run_id"],
            ["meta.ingestion_run.ingestion_run_id"],
            name="fk_nflverse_schedule_ingestion_run",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["meta.source.source_id"],
            name="fk_nflverse_schedule_source",
        ),
        sa.PrimaryKeyConstraint(
            "raw_schedule_id",
            name="pk_nflverse_schedule",
        ),
        sa.UniqueConstraint(
            "source_id",
            "source_game_id",
            "source_record_hash",
            name="uq_nflverse_schedule_source_game_hash",
        ),
        schema="raw",
    )

    op.create_index(
        "ix_nflverse_schedule_source_game_id",
        "nflverse_schedule",
        ["source_game_id"],
        unique=False,
        schema="raw",
    )

    op.create_index(
        "ix_nflverse_schedule_season_week",
        "nflverse_schedule",
        ["season", "week"],
        unique=False,
        schema="raw",
    )

    op.create_index(
        "ix_nflverse_schedule_observed_at",
        "nflverse_schedule",
        ["observed_at"],
        unique=False,
        schema="raw",
    )

    op.create_index(
        "ix_nflverse_schedule_ingestion_run_id",
        "nflverse_schedule",
        ["ingestion_run_id"],
        unique=False,
        schema="raw",
    )

def downgrade() -> None:
    """Drop the raw NFLverse schedule ingestion table."""

    op.drop_index(
        "ix_nflverse_schedule_ingestion_run_id",
        table_name="nflverse_schedule",
        schema="raw",
    )

    op.drop_index(
        "ix_nflverse_schedule_observed_at",
        table_name="nflverse_schedule",
        schema="raw",
    )

    op.drop_index(
        "ix_nflverse_schedule_season_week",
        table_name="nflverse_schedule",
        schema="raw",
    )

    op.drop_index(
        "ix_nflverse_schedule_source_game_id",
        table_name="nflverse_schedule",
        schema="raw",
    )

    op.drop_table(
        "nflverse_schedule",
        schema="raw",
    )