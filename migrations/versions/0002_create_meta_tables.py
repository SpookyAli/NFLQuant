"""create meta tables

Revision ID: c1869d48f4f3
Revises: 8927672da7bd
Create Date: 2026-09-18 15:53:16.589022

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'c1869d48f4f3'
down_revision: str | Sequence[str] | None = '8927672da7bd'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create source registry and ingestion lineage tables."""

    op.create_table(
        "source",
        sa.Column(
            "source_id",
            sa.BigInteger(),
            sa.Identity(),
            nullable=False,
        ),
        sa.Column(
            "source_code",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "source_name",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "source_kind",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "provider",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "base_url",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            """
            source_kind IN (
                'sports_data',
                'market_data',
                'weather',
                'external_dataset'
            )
            """,
            name="ck_source_kind",
        ),
        sa.PrimaryKeyConstraint(
            "source_id",
            name="pk_source",
        ),
        sa.UniqueConstraint(
            "source_code",
            name="uq_source_code",
        ),
        schema="meta",
    )

    op.create_table(
        "ingestion_run",
        sa.Column(
            "ingestion_run_id",
            sa.BigInteger(),
            sa.Identity(),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "dataset_name",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "finished_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "parameters",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "records_extracted",
            sa.BigInteger(),
            nullable=True,
        ),
        sa.Column(
            "records_inserted",
            sa.BigInteger(),
            nullable=True,
        ),
        sa.Column(
            "records_updated",
            sa.BigInteger(),
            nullable=True,
        ),
        sa.Column(
            "records_rejected",
            sa.BigInteger(),
            nullable=True,
        ),
        sa.Column(
            "error_message",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            """
            status IN (
                'running',
                'succeeded',
                'failed',
                'partial'
            )
            """,
            name="ck_ingestion_run_status",
        ),
        sa.CheckConstraint(
            "finished_at IS NULL OR finished_at >= started_at",
            name="ck_ingestion_run_finished_at",
        ),
        sa.CheckConstraint(
            "records_extracted IS NULL OR records_extracted >= 0",
            name="ck_ingestion_run_records_extracted",
        ),
        sa.CheckConstraint(
            "records_inserted IS NULL OR records_inserted >= 0",
            name="ck_ingestion_run_records_inserted",
        ),
        sa.CheckConstraint(
            "records_updated IS NULL OR records_updated >= 0",
            name="ck_ingestion_run_records_updated",
        ),
        sa.CheckConstraint(
            "records_rejected IS NULL OR records_rejected >= 0",
            name="ck_ingestion_run_records_rejected",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["meta.source.source_id"],
            name="fk_ingestion_run_source_id_source",
        ),
        sa.PrimaryKeyConstraint(
            "ingestion_run_id",
            name="pk_ingestion_run",
        ),
        schema="meta",
    )

    op.create_index(
        "ix_ingestion_run_source_id",
        "ingestion_run",
        ["source_id"],
        unique=False,
        schema="meta",
    )

    op.create_index(
        "ix_ingestion_run_dataset_name",
        "ingestion_run",
        ["dataset_name"],
        unique=False,
        schema="meta",
    )

    op.create_index(
        "ix_ingestion_run_started_at",
        "ingestion_run",
        ["started_at"],
        unique=False,
        schema="meta",
    )


def downgrade() -> None:
    """Drop source registry and ingestion lineage tables."""

    op.drop_index(
        "ix_ingestion_run_started_at",
        table_name="ingestion_run",
        schema="meta",
    )

    op.drop_index(
        "ix_ingestion_run_dataset_name",
        table_name="ingestion_run",
        schema="meta",
    )

    op.drop_index(
        "ix_ingestion_run_source_id",
        table_name="ingestion_run",
        schema="meta",
    )

    op.drop_table(
        "ingestion_run",
        schema="meta",
    )

    op.drop_table(
        "source",
        schema="meta",
    )