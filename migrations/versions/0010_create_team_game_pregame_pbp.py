"""Create pregame rolling PBP features.

Revision ID: 7fb07a7b6017
Revises: 68f7f5074e64
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7fb07a7b6017"
down_revision: str | Sequence[str] | None = "68f7f5074e64"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen migration contract; never import evolving application metric definitions.
WINDOWS = ("l3", "l5", "season")
RATE_METRICS = (
    "offense_success_rate",
    "offense_explosive_rate",
    "offense_dropback_rate",
    "neutral_dropback_rate",
    "defense_success_rate_allowed",
    "defense_explosive_rate_allowed",
    "defense_dropback_rate_faced",
    "neutral_dropback_rate_faced",
)
OTHER_METRICS = (
    "offense_epa_per_play",
    "offense_plays_per_drive",
    "offense_avg_game_clock_seconds_between_plays",
    "offense_plays_per_game",
    "offense_drives_per_game",
    "defense_epa_allowed_per_play",
    "defense_plays_per_drive_allowed",
    "defense_avg_game_clock_seconds_between_plays_allowed",
    "defense_plays_per_game",
    "defense_drives_faced_per_game",
)
COUNT_COLUMNS = (
    "history_games_prior",
    "season_games_prior",
    "l3_games",
    "l5_games",
    "season_games",
    "source_history_rows",
)


def upgrade() -> None:
    """Add only the pregame table to the existing features schema."""

    op.create_table(
        "team_game_pregame_pbp",
        sa.Column("team_game_pregame_pbp_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("game_id", sa.BigInteger(), nullable=False),
        sa.Column("team_id", sa.BigInteger(), nullable=False),
        sa.Column("opponent_team_id", sa.BigInteger(), nullable=False),
        sa.Column("is_home", sa.Boolean(), nullable=False),
        sa.Column("target_kickoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("feature_version", sa.String(length=32), nullable=False),
        sa.Column("source_feature_version", sa.String(length=32), nullable=False),
        *(sa.Column(column, sa.Integer(), nullable=False) for column in COUNT_COLUMNS),
        *(
            sa.Column(f"{window}_{metric}", sa.Double(), nullable=True)
            for window in WINDOWS
            for metric in RATE_METRICS + OTHER_METRICS
        ),
        sa.Column("source_max_updated_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("team_game_pregame_pbp_id", name="pk_team_game_pregame_pbp"),
        sa.UniqueConstraint(
            "game_id",
            "team_id",
            "feature_version",
            name="uq_team_game_pregame_pbp_game_team_version",
        ),
        sa.CheckConstraint(
            "team_id <> opponent_team_id", name="ck_team_game_pregame_pbp_teams_different"
        ),
        *(
            sa.CheckConstraint(f"{column} >= 0", name=f"ck_team_game_pregame_pbp_{column}")
            for column in COUNT_COLUMNS
            if column not in ("l3_games", "l5_games")
        ),
        sa.CheckConstraint("l3_games BETWEEN 0 AND 3", name="ck_team_game_pregame_pbp_l3_games"),
        sa.CheckConstraint("l5_games BETWEEN 0 AND 5", name="ck_team_game_pregame_pbp_l5_games"),
        *(
            sa.CheckConstraint(
                f"{window}_{metric} IS NULL OR {window}_{metric} BETWEEN 0 AND 1",
                name=f"ck_team_game_pregame_pbp_{window}_{metric}",
            )
            for window in WINDOWS
            for metric in RATE_METRICS
        ),
        sa.ForeignKeyConstraint(
            ["game_id"], ["core.game.game_id"], name="fk_team_game_pregame_pbp_game"
        ),
        sa.ForeignKeyConstraint(
            ["team_id"], ["core.team.team_id"], name="fk_team_game_pregame_pbp_team"
        ),
        sa.ForeignKeyConstraint(
            ["opponent_team_id"], ["core.team.team_id"], name="fk_team_game_pregame_pbp_opponent"
        ),
        schema="features",
    )
    op.create_index(
        "ix_team_game_pregame_pbp_team_kickoff",
        "team_game_pregame_pbp",
        ["team_id", "target_kickoff_at"],
        schema="features",
    )
    op.create_index(
        "ix_team_game_pregame_pbp_version_kickoff",
        "team_game_pregame_pbp",
        ["feature_version", "target_kickoff_at"],
        schema="features",
    )


def downgrade() -> None:
    """Remove only this table and its indexes; preserve the features schema."""

    op.drop_index(
        "ix_team_game_pregame_pbp_version_kickoff",
        table_name="team_game_pregame_pbp",
        schema="features",
    )
    op.drop_index(
        "ix_team_game_pregame_pbp_team_kickoff",
        table_name="team_game_pregame_pbp",
        schema="features",
    )
    op.drop_table("team_game_pregame_pbp", schema="features")
