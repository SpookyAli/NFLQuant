"""create core game tables

Revision ID: 3a620b7353b1
Revises: fb019b0dd86e
Create Date: 2026-09-18 16:04:32.146178

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '3a620b7353b1'
down_revision: str | Sequence[str] | None = 'fb019b0dd86e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create canonical game, external identifier, and result tables."""

    op.create_table(
        "game",
        sa.Column(
            "game_id",
            sa.BigInteger(),
            sa.Identity(),
            nullable=False,
        ),
        sa.Column(
            "season",
            sa.SmallInteger(),
            nullable=False,
        ),
        sa.Column(
            "season_phase",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "week",
            sa.SmallInteger(),
            nullable=True,
        ),
        sa.Column(
            "round_code",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "kickoff_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "home_team_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "away_team_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "venue_name",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "neutral_site",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "game_status",
            sa.Text(),
            server_default=sa.text("'scheduled'"),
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
            "season >= 1920",
            name="ck_game_season",
        ),
        sa.CheckConstraint(
            """
            season_phase IN (
                'preseason',
                'regular',
                'postseason'
            )
            """,
            name="ck_game_season_phase",
        ),
        sa.CheckConstraint(
            """
            game_status IN (
                'scheduled',
                'in_progress',
                'final',
                'postponed',
                'cancelled'
            )
            """,
            name="ck_game_status",
        ),
        sa.CheckConstraint(
            "week IS NULL OR week >= 0",
            name="ck_game_week",
        ),
        sa.CheckConstraint(
            "home_team_id <> away_team_id",
            name="ck_game_teams_different",
        ),
        sa.ForeignKeyConstraint(
            ["home_team_id"],
            ["core.team.team_id"],
            name="fk_game_home_team_id_team",
        ),
        sa.ForeignKeyConstraint(
            ["away_team_id"],
            ["core.team.team_id"],
            name="fk_game_away_team_id_team",
        ),
        sa.PrimaryKeyConstraint(
            "game_id",
            name="pk_game",
        ),
        sa.UniqueConstraint(
            "season",
            "season_phase",
            "week",
            "home_team_id",
            "away_team_id",
            name="uq_game_season_phase_week_teams",
        ),
        schema="core",
    )

    op.create_index(
        "ix_game_season_week",
        "game",
        ["season", "week"],
        unique=False,
        schema="core",
    )

    op.create_index(
        "ix_game_kickoff_at",
        "game",
        ["kickoff_at"],
        unique=False,
        schema="core",
    )

    op.create_index(
        "ix_game_home_team_id",
        "game",
        ["home_team_id"],
        unique=False,
        schema="core",
    )

    op.create_index(
        "ix_game_away_team_id",
        "game",
        ["away_team_id"],
        unique=False,
        schema="core",
    )

    op.create_table(
        "game_external_id",
        sa.Column(
            "game_external_id",
            sa.BigInteger(),
            sa.Identity(),
            nullable=False,
        ),
        sa.Column(
            "game_id",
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
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["game_id"],
            ["core.game.game_id"],
            name="fk_game_external_id_game_id_game",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["meta.source.source_id"],
            name="fk_game_external_id_source_id_source",
        ),
        sa.PrimaryKeyConstraint(
            "game_external_id",
            name="pk_game_external_id",
        ),
        sa.UniqueConstraint(
            "source_id",
            "external_id",
            name="uq_game_external_id_source_external",
        ),
        schema="core",
    )

    op.create_index(
        "ix_game_external_id_game_id",
        "game_external_id",
        ["game_id"],
        unique=False,
        schema="core",
    )

    op.create_table(
        "game_result",
        sa.Column(
            "game_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "home_score",
            sa.SmallInteger(),
            nullable=False,
        ),
        sa.Column(
            "away_score",
            sa.SmallInteger(),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "ingestion_run_id",
            sa.BigInteger(),
            nullable=True,
        ),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "home_score >= 0",
            name="ck_game_result_home_score",
        ),
        sa.CheckConstraint(
            "away_score >= 0",
            name="ck_game_result_away_score",
        ),
        sa.ForeignKeyConstraint(
            ["game_id"],
            ["core.game.game_id"],
            name="fk_game_result_game_id_game",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["meta.source.source_id"],
            name="fk_game_result_source_id_source",
        ),
        sa.ForeignKeyConstraint(
            ["ingestion_run_id"],
            ["meta.ingestion_run.ingestion_run_id"],
            name="fk_game_result_ingestion_run_id_ingestion_run",
        ),
        sa.PrimaryKeyConstraint(
            "game_id",
            name="pk_game_result",
        ),
        schema="core",
    )


def downgrade() -> None:
    """Drop canonical game, external identifier, and result tables."""

    op.drop_table(
        "game_result",
        schema="core",
    )

    op.drop_index(
        "ix_game_external_id_game_id",
        table_name="game_external_id",
        schema="core",
    )

    op.drop_table(
        "game_external_id",
        schema="core",
    )

    op.drop_index(
        "ix_game_away_team_id",
        table_name="game",
        schema="core",
    )

    op.drop_index(
        "ix_game_home_team_id",
        table_name="game",
        schema="core",
    )

    op.drop_index(
        "ix_game_kickoff_at",
        table_name="game",
        schema="core",
    )

    op.drop_index(
        "ix_game_season_week",
        table_name="game",
        schema="core",
    )

    op.drop_table(
        "game",
        schema="core",
    )