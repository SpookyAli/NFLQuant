"""create database schemas

Revision ID: 8927672da7bd
Revises: 
Create Date: 2026-09-18 15:44:07.008378

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8927672da7bd"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the initial NFL Quant database schemas."""

    op.execute(sa.schema.CreateSchema("meta"))
    op.execute(sa.schema.CreateSchema("core"))
    op.execute(sa.schema.CreateSchema("raw"))


def downgrade() -> None:
    """Drop the initial NFL Quant database schemas."""

    op.execute(sa.schema.DropSchema("raw"))
    op.execute(sa.schema.DropSchema("core"))
    op.execute(sa.schema.DropSchema("meta"))
