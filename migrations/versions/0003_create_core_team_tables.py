"""create core team tables

Revision ID: fb019b0dd86e
Revises: c1869d48f4f3
Create Date: 2026-09-18 15:59:41.542812

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'fb019b0dd86e'
down_revision: str | Sequence[str] | None = 'c1869d48f4f3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create canonical team and external team identifier tables."""

    op.create_table(
        "team",
        sa.Column(
            "team_id",
            sa.BigInteger(),
            sa.Identity(),
            nullable=False,
        ),
        sa.Column(
            "team_code",
            sa.String(length=8),
            nullable=False,
        ),
        sa.Column(
            "canonical_name",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "city",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "nickname",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "conference",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "division",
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
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "conference IS NULL OR conference IN ('AFC', 'NFC')",
            name="ck_team_conference",
        ),
        sa.CheckConstraint(
            """
            division IS NULL
            OR division IN ('East', 'North', 'South', 'West')
            """,
            name="ck_team_division",
        ),
        sa.PrimaryKeyConstraint(
            "team_id",
            name="pk_team",
        ),
        sa.UniqueConstraint(
            "team_code",
            name="uq_team_code",
        ),
        schema="core",
    )

    op.create_table(
        "team_external_id",
        sa.Column(
            "team_external_id",
            sa.BigInteger(),
            sa.Identity(),
            nullable=False,
        ),
        sa.Column(
            "team_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "external_id",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "external_name",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "valid_from",
            sa.Date(),
            nullable=True,
        ),
        sa.Column(
            "valid_to",
            sa.Date(),
            nullable=True,
        ),
        sa.Column(
            "is_primary",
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
            valid_to IS NULL
            OR valid_from IS NULL
            OR valid_to >= valid_from
            """,
            name="ck_team_external_id_validity",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["core.team.team_id"],
            name="fk_team_external_id_team_id_team",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["meta.source.source_id"],
            name="fk_team_external_id_source_id_source",
        ),
        sa.PrimaryKeyConstraint(
            "team_external_id",
            name="pk_team_external_id",
        ),
        sa.UniqueConstraint(
            "source_id",
            "external_id",
            name="uq_team_external_id_source_external",
        ),
        schema="core",
    )

    op.create_index(
        "ix_team_external_id_team_id",
        "team_external_id",
        ["team_id"],
        unique=False,
        schema="core",
    )


def downgrade() -> None:
    """Drop canonical team and external team identifier tables."""

    op.drop_index(
        "ix_team_external_id_team_id",
        table_name="team_external_id",
        schema="core",
    )

    op.drop_table(
        "team_external_id",
        schema="core",
    )

    op.drop_table(
        "team",
        schema="core",
    )