"""Persist Team Game Elo Context V1.

Revision ID: 3ae72b90c614
Revises: 29d1f30457b8
"""

import sqlalchemy as sa
from alembic import op

revision = "3ae72b90c614"
down_revision = "29d1f30457b8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "team_game_elo_context",
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("core.game.game_id"), nullable=False),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("core.team.team_id"), nullable=False),
        sa.Column(
            "opponent_team_id", sa.BigInteger(), sa.ForeignKey("core.team.team_id"), nullable=False
        ),
        sa.Column("season", sa.SmallInteger(), nullable=False),
        sa.Column("season_phase", sa.Text(), nullable=False),
        sa.Column("week", sa.SmallInteger(), nullable=True),
        sa.Column("target_kickoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_home", sa.Boolean(), nullable=False),
        sa.Column("neutral_site", sa.Boolean(), nullable=False),
        sa.Column("feature_version", sa.String(32), nullable=False),
        sa.Column("pregame_elo_rating", sa.Double(), nullable=False),
        sa.Column("games_prior", sa.Integer(), nullable=False),
        sa.Column("season_games_prior", sa.Integer(), nullable=False),
        sa.Column("source_fingerprint", sa.String(64), nullable=False),
        *(
            sa.Column(
                field,
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            )
            for field in ("created_at", "updated_at")
        ),
        sa.PrimaryKeyConstraint("game_id", "team_id", "feature_version"),
        sa.CheckConstraint("team_id <> opponent_team_id", name="ck_elo_context_opponent"),
        sa.CheckConstraint("season >= 2018", name="ck_elo_context_season"),
        sa.CheckConstraint(
            "season_phase IN ('regular', 'postseason')", name="ck_elo_context_phase"
        ),
        sa.CheckConstraint("week IS NULL OR week >= 0", name="ck_elo_context_week"),
        sa.CheckConstraint(
            "pregame_elo_rating > '-Infinity'::double precision AND "
            "pregame_elo_rating < 'Infinity'::double precision",
            name="ck_elo_context_finite_rating",
        ),
        sa.CheckConstraint("games_prior >= 0", name="ck_elo_context_games_prior"),
        sa.CheckConstraint("season_games_prior >= 0", name="ck_elo_context_season_games_prior"),
        sa.CheckConstraint(
            "season_games_prior <= games_prior", name="ck_elo_context_nested_counts"
        ),
        schema="features",
    )
    op.create_index(
        "ix_elo_context_season_version",
        "team_game_elo_context",
        ["season", "feature_version"],
        schema="features",
    )
    op.create_index(
        "ix_elo_context_team_version_kickoff",
        "team_game_elo_context",
        ["team_id", "feature_version", "target_kickoff_at"],
        schema="features",
    )


def downgrade():
    for name in ("ix_elo_context_team_version_kickoff", "ix_elo_context_season_version"):
        op.drop_index(name, table_name="team_game_elo_context", schema="features")
    op.drop_table("team_game_elo_context", schema="features")
