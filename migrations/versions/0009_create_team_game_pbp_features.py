"""Create completed-game team PBP feature summaries.

Revision ID: 68f7f5074e64
Revises: d50f1203018f
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "68f7f5074e64"
down_revision: str | Sequence[str] | None = "d50f1203018f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# This migration owns its immutable schema contract, independent of application code.
COUNT_COLUMNS = (
    "offense_plays",
    "offense_successes",
    "offense_explosive_plays",
    "offense_dropbacks",
    "offense_designed_rushes",
    "neutral_offense_plays",
    "neutral_dropbacks",
    "neutral_designed_rushes",
    "offense_drives",
    "defense_plays",
    "defense_successes_allowed",
    "defense_explosive_plays_allowed",
    "defense_dropbacks_faced",
    "defense_designed_rushes_faced",
    "neutral_defense_plays",
    "neutral_dropbacks_faced",
    "neutral_designed_rushes_faced",
    "defense_drives_faced",
    "source_event_count",
)
RATE_COLUMNS = (
    "offense_success_rate",
    "offense_explosive_rate",
    "offense_dropback_rate",
    "neutral_dropback_rate",
    "defense_success_rate_allowed",
    "defense_explosive_rate_allowed",
    "defense_dropback_rate_faced",
    "neutral_dropback_rate_faced",
)
VALUE_COLUMNS = (
    "offense_epa_total",
    "offense_epa_per_play",
    "offense_plays_per_drive",
    "offense_avg_game_clock_seconds_between_plays",
    "defense_epa_allowed_total",
    "defense_epa_allowed_per_play",
    "defense_plays_per_drive_allowed",
    "defense_avg_game_clock_seconds_between_plays_allowed",
)


def upgrade() -> None:
    """Create the first feature schema and its completed-game summary table."""

    op.execute(sa.schema.CreateSchema("features"))
    op.create_table(
        "team_game_pbp",
        sa.Column("team_game_pbp_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("game_id", sa.BigInteger(), nullable=False),
        sa.Column("team_id", sa.BigInteger(), nullable=False),
        sa.Column("opponent_team_id", sa.BigInteger(), nullable=False),
        sa.Column("is_home", sa.Boolean(), nullable=False),
        sa.Column("feature_version", sa.String(length=32), nullable=False),
        *(sa.Column(column, sa.Integer(), nullable=False) for column in COUNT_COLUMNS),
        *(sa.Column(column, sa.Double(), nullable=True) for column in RATE_COLUMNS + VALUE_COLUMNS),
        sa.Column("source_max_observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=False),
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
        sa.PrimaryKeyConstraint("team_game_pbp_id", name="pk_team_game_pbp"),
        sa.UniqueConstraint(
            "game_id", "team_id", "feature_version", name="uq_team_game_pbp_game_team_version"
        ),
        sa.CheckConstraint("team_id <> opponent_team_id", name="ck_team_game_pbp_teams_different"),
        *(
            sa.CheckConstraint(f"{column} >= 0", name=f"ck_team_game_pbp_{column}")
            for column in COUNT_COLUMNS
        ),
        *(
            sa.CheckConstraint(
                f"{column} IS NULL OR {column} BETWEEN 0 AND 1", name=f"ck_team_game_pbp_{column}"
            )
            for column in RATE_COLUMNS
        ),
        sa.ForeignKeyConstraint(["game_id"], ["core.game.game_id"], name="fk_team_game_pbp_game"),
        sa.ForeignKeyConstraint(["team_id"], ["core.team.team_id"], name="fk_team_game_pbp_team"),
        sa.ForeignKeyConstraint(
            ["opponent_team_id"], ["core.team.team_id"], name="fk_team_game_pbp_opponent_team"
        ),
        schema="features",
    )
    op.create_index(
        "ix_team_game_pbp_team_version",
        "team_game_pbp",
        ["team_id", "feature_version"],
        schema="features",
    )


def downgrade() -> None:
    """Remove the summary table and its now-empty feature schema."""

    op.drop_index("ix_team_game_pbp_team_version", table_name="team_game_pbp", schema="features")
    op.drop_table("team_game_pbp", schema="features")
    op.execute(sa.schema.DropSchema("features"))
