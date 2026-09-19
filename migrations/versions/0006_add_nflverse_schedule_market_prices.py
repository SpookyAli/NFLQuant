"""add nflverse schedule market prices

Revision ID: a0c417fb7cb9
Revises: 06559bac6438
Create Date: 2026-09-18 16:24:31.075533

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a0c417fb7cb9'
down_revision: str | Sequence[str] | None = '06559bac6438'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add closing market prices to the raw NFLverse schedule table."""

    op.add_column(
        "nflverse_schedule",
        sa.Column(
            "away_moneyline",
            sa.Integer(),
            nullable=True,
        ),
        schema="raw",
    )

    op.add_column(
        "nflverse_schedule",
        sa.Column(
            "home_moneyline",
            sa.Integer(),
            nullable=True,
        ),
        schema="raw",
    )

    op.add_column(
        "nflverse_schedule",
        sa.Column(
            "away_spread_odds",
            sa.Integer(),
            nullable=True,
        ),
        schema="raw",
    )

    op.add_column(
        "nflverse_schedule",
        sa.Column(
            "home_spread_odds",
            sa.Integer(),
            nullable=True,
        ),
        schema="raw",
    )

    op.add_column(
        "nflverse_schedule",
        sa.Column(
            "under_odds",
            sa.Integer(),
            nullable=True,
        ),
        schema="raw",
    )

    op.add_column(
        "nflverse_schedule",
        sa.Column(
            "over_odds",
            sa.Integer(),
            nullable=True,
        ),
        schema="raw",
    )


def downgrade() -> None:
    """Remove closing market prices from the raw NFLverse schedule table."""

    op.drop_column(
        "nflverse_schedule",
        "over_odds",
        schema="raw",
    )

    op.drop_column(
        "nflverse_schedule",
        "under_odds",
        schema="raw",
    )

    op.drop_column(
        "nflverse_schedule",
        "home_spread_odds",
        schema="raw",
    )

    op.drop_column(
        "nflverse_schedule",
        "away_spread_odds",
        schema="raw",
    )

    op.drop_column(
        "nflverse_schedule",
        "home_moneyline",
        schema="raw",
    )

    op.drop_column(
        "nflverse_schedule",
        "away_moneyline",
        schema="raw",
    )