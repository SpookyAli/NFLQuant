"""Create the shared game-level model feature matrix.

Revision ID: a3a6377a19d8
Revises: 7fb07a7b6017
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3a6377a19d8"
down_revision: str | Sequence[str] | None = "7fb07a7b6017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Immutable migration contract, independent of future application feature versions.
CONTEXT_FIELDS = (
    "history_games_prior",
    "season_games_prior",
    "l3_games",
    "l5_games",
    "season_games",
)
ROLLING_METRICS = (
    "offense_epa_per_play",
    "offense_success_rate",
    "offense_explosive_rate",
    "offense_dropback_rate",
    "neutral_dropback_rate",
    "offense_plays_per_drive",
    "offense_avg_game_clock_seconds_between_plays",
    "offense_plays_per_game",
    "offense_drives_per_game",
    "defense_epa_allowed_per_play",
    "defense_success_rate_allowed",
    "defense_explosive_rate_allowed",
    "defense_dropback_rate_faced",
    "neutral_dropback_rate_faced",
    "defense_plays_per_drive_allowed",
    "defense_avg_game_clock_seconds_between_plays_allowed",
    "defense_plays_per_game",
    "defense_drives_faced_per_game",
)


def rolling_column_name(side: str, window: str, metric: str) -> str:
    """Avoid PostgreSQL's 63-byte identifier truncation for two SEASON clock columns."""

    if window == "season" and metric == "defense_avg_game_clock_seconds_between_plays_allowed":
        metric = "defense_avg_game_clock_secs_between_plays_allowed"
    return f"{side}_{window}_{metric}"


def upgrade() -> None:
    """Create the first Models schema object with a lossless home/away pregame pivot."""

    op.execute(sa.schema.CreateSchema("models"))
    op.create_table(
        "game_feature_matrix",
        sa.Column("game_feature_matrix_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("game_id", sa.BigInteger(), nullable=False),
        sa.Column("matrix_version", sa.String(length=32), nullable=False),
        sa.Column("source_feature_version", sa.String(length=32), nullable=False),
        sa.Column("season", sa.SmallInteger(), nullable=False),
        sa.Column("season_phase", sa.Text(), nullable=False),
        sa.Column("week", sa.SmallInteger(), nullable=True),
        sa.Column("kickoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("home_team_id", sa.BigInteger(), nullable=False),
        sa.Column("away_team_id", sa.BigInteger(), nullable=False),
        sa.Column("game_status", sa.Text(), nullable=False),
        sa.Column("neutral_site", sa.Boolean(), nullable=False),
        sa.Column("is_postseason", sa.Boolean(), nullable=False),
        *(
            sa.Column(f"{side}_{field}", sa.Integer(), nullable=False)
            for side in ("home", "away")
            for field in CONTEXT_FIELDS
        ),
        *(
            sa.Column(rolling_column_name(side, window, metric), sa.Double(), nullable=True)
            for side in ("home", "away")
            for window in ("l3", "l5", "season")
            for metric in ROLLING_METRICS
        ),
        sa.Column("target_home_margin", sa.Integer(), nullable=True),
        sa.Column("target_total_points", sa.Integer(), nullable=True),
        sa.Column("home_source_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("away_source_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("source_max_updated_at", sa.DateTime(timezone=True), nullable=False),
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
        sa.PrimaryKeyConstraint("game_feature_matrix_id", name="pk_game_feature_matrix"),
        sa.UniqueConstraint(
            "game_id", "matrix_version", name="uq_game_feature_matrix_game_version"
        ),
        sa.CheckConstraint(
            "home_team_id <> away_team_id", name="ck_game_feature_matrix_teams_different"
        ),
        sa.ForeignKeyConstraint(
            ["game_id"], ["core.game.game_id"], name="fk_game_feature_matrix_game"
        ),
        sa.ForeignKeyConstraint(
            ["home_team_id"], ["core.team.team_id"], name="fk_game_feature_matrix_home_team"
        ),
        sa.ForeignKeyConstraint(
            ["away_team_id"], ["core.team.team_id"], name="fk_game_feature_matrix_away_team"
        ),
        schema="models",
    )
    op.create_index(
        "ix_game_feature_matrix_version_season_kickoff",
        "game_feature_matrix",
        ["matrix_version", "season", "kickoff_at"],
        schema="models",
    )


def downgrade() -> None:
    """Drop the matrix and its now-empty Models schema."""

    op.drop_index(
        "ix_game_feature_matrix_version_season_kickoff",
        table_name="game_feature_matrix",
        schema="models",
    )
    op.drop_table("game_feature_matrix", schema="models")
    op.execute(sa.schema.DropSchema("models"))
