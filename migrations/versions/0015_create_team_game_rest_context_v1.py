"""Canonical same-season kickoff rest context.

Revision ID: e5a7b9c013d4
Revises: d4f6a8b902c3
"""

import sqlalchemy as sa
from alembic import op

revision = "e5a7b9c013d4"
down_revision = "d4f6a8b902c3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "team_game_rest_context",
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("core.game.game_id"), nullable=False),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("core.team.team_id"), nullable=False),
        sa.Column(
            "opponent_team_id", sa.BigInteger(), sa.ForeignKey("core.team.team_id"), nullable=False
        ),
        sa.Column("is_home", sa.Boolean(), nullable=False),
        sa.Column("season", sa.SmallInteger(), nullable=False),
        sa.Column("target_kickoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("feature_version", sa.String(32), nullable=False),
        sa.Column("previous_game_id", sa.BigInteger(), sa.ForeignKey("core.game.game_id")),
        sa.Column("previous_kickoff_at", sa.DateTime(timezone=True)),
        sa.Column("rest_hours_since_previous_kickoff", sa.Double()),
        sa.Column("short_rest_flag", sa.Boolean()),
        sa.Column("extended_rest_flag", sa.Boolean()),
        sa.Column("games_in_prior_14_days", sa.Integer(), nullable=False),
        sa.Column("games_in_prior_21_days", sa.Integer(), nullable=False),
        sa.Column("source_fingerprint", sa.String(64), nullable=False),
        *(
            sa.Column(
                k,
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            )
            for k in ("created_at", "updated_at")
        ),
        sa.PrimaryKeyConstraint("game_id", "team_id", "feature_version"),
        sa.CheckConstraint("team_id <> opponent_team_id", name="ck_rest_opponent"),
        sa.CheckConstraint("previous_game_id <> game_id", name="ck_rest_previous_identity"),
        sa.CheckConstraint(
            "rest_hours_since_previous_kickoff > 0 AND "
            "rest_hours_since_previous_kickoff < 'Infinity'::double precision",
            name="ck_rest_positive_hours",
        ),
        sa.CheckConstraint(
            "games_in_prior_14_days >= 0 AND games_in_prior_21_days >= games_in_prior_14_days",
            name="ck_rest_counts",
        ),
        sa.CheckConstraint(
            """
            (previous_game_id IS NULL AND previous_kickoff_at IS NULL
             AND rest_hours_since_previous_kickoff IS NULL AND short_rest_flag IS NULL
             AND extended_rest_flag IS NULL AND games_in_prior_14_days = 0
             AND games_in_prior_21_days = 0)
            OR (previous_game_id IS NOT NULL AND previous_kickoff_at IS NOT NULL
             AND rest_hours_since_previous_kickoff IS NOT NULL
             AND short_rest_flag IS NOT NULL AND extended_rest_flag IS NOT NULL)
        """,
            name="ck_rest_nullability",
        ),
        sa.CheckConstraint(
            "short_rest_flag = (rest_hours_since_previous_kickoff < 156.0)",
            name="ck_rest_short_threshold",
        ),
        sa.CheckConstraint(
            "extended_rest_flag = (rest_hours_since_previous_kickoff > 180.0)",
            name="ck_rest_extended_threshold",
        ),
        schema="features",
    )
    op.create_index(
        "ix_rest_team_version_kickoff",
        "team_game_rest_context",
        ["team_id", "feature_version", "target_kickoff_at"],
        schema="features",
    )
    op.create_index(
        "ix_rest_season_version",
        "team_game_rest_context",
        ["season", "feature_version"],
        schema="features",
    )


def downgrade():
    op.drop_index("ix_rest_season_version", table_name="team_game_rest_context", schema="features")
    op.drop_index(
        "ix_rest_team_version_kickoff", table_name="team_game_rest_context", schema="features"
    )
    op.drop_table("team_game_rest_context", schema="features")
