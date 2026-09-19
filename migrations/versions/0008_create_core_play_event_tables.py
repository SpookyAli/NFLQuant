"""Create canonical play event and source identity tables.

Revision ID: d50f1203018f
Revises: 947fc4bd6264
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d50f1203018f"
down_revision: str | Sequence[str] | None = "947fc4bd6264"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the current-state play layer without duplicating source payloads."""

    op.create_table(
        "play_event",
        sa.Column("play_event_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("game_id", sa.BigInteger(), nullable=False),
        sa.Column("event_sequence", sa.BigInteger(), nullable=False),
        sa.Column("drive_number", sa.Integer(), nullable=True),
        sa.Column("quarter", sa.SmallInteger(), nullable=False),
        sa.Column("down", sa.SmallInteger(), nullable=True),
        sa.Column("game_clock", sa.Text(), nullable=True),
        sa.Column("quarter_seconds_remaining", sa.SmallInteger(), nullable=True),
        sa.Column("possession_team_id", sa.BigInteger(), nullable=True),
        sa.Column("defense_team_id", sa.BigInteger(), nullable=True),
        sa.Column("play_type", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("yards_to_go", sa.Double(), nullable=True),
        sa.Column("yardline_100", sa.Double(), nullable=True),
        sa.Column("yards_gained", sa.Double(), nullable=True),
        sa.Column("shotgun", sa.Boolean(), nullable=True),
        sa.Column("no_huddle", sa.Boolean(), nullable=True),
        sa.Column("qb_dropback", sa.Boolean(), nullable=True),
        sa.Column("qb_scramble", sa.Boolean(), nullable=True),
        sa.Column("pass_length", sa.Text(), nullable=True),
        sa.Column("pass_location", sa.Text(), nullable=True),
        sa.Column("air_yards", sa.Double(), nullable=True),
        sa.Column("yards_after_catch", sa.Double(), nullable=True),
        sa.Column("run_location", sa.Text(), nullable=True),
        sa.Column("run_gap", sa.Text(), nullable=True),
        sa.Column("score_differential", sa.Double(), nullable=True),
        sa.Column("ep", sa.Double(), nullable=True),
        sa.Column("epa", sa.Double(), nullable=True),
        sa.Column("wp", sa.Double(), nullable=True),
        sa.Column("wpa", sa.Double(), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("source_id", sa.BigInteger(), nullable=False),
        sa.Column("ingestion_run_id", sa.BigInteger(), nullable=False),
        sa.Column("source_record_hash", sa.String(length=64), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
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
        sa.PrimaryKeyConstraint("play_event_id", name="pk_play_event"),
        sa.UniqueConstraint("game_id", "event_sequence", name="uq_play_event_game_sequence"),
        sa.CheckConstraint("event_sequence >= 0", name="ck_play_event_event_sequence"),
        sa.CheckConstraint("down IS NULL OR down BETWEEN 1 AND 4", name="ck_play_event_down"),
        sa.CheckConstraint(
            "quarter_seconds_remaining IS NULL OR quarter_seconds_remaining BETWEEN 0 AND 900",
            name="ck_play_event_quarter_seconds_remaining",
        ),
        sa.CheckConstraint(
            "possession_team_id IS NULL OR defense_team_id IS NULL "
            "OR possession_team_id <> defense_team_id",
            name="ck_play_event_teams_different",
        ),
        sa.ForeignKeyConstraint(["game_id"], ["core.game.game_id"], name="fk_play_event_game"),
        sa.ForeignKeyConstraint(
            ["possession_team_id"], ["core.team.team_id"], name="fk_play_event_possession_team"
        ),
        sa.ForeignKeyConstraint(
            ["defense_team_id"], ["core.team.team_id"], name="fk_play_event_defense_team"
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["meta.source.source_id"], name="fk_play_event_source"
        ),
        sa.ForeignKeyConstraint(
            ["ingestion_run_id"],
            ["meta.ingestion_run.ingestion_run_id"],
            name="fk_play_event_ingestion_run",
        ),
        schema="core",
    )
    for column in ("possession_team_id", "defense_team_id", "play_type"):
        op.create_index(f"ix_play_event_{column}", "play_event", [column], schema="core")

    op.create_table(
        "play_event_external_id",
        sa.Column("play_event_external_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("play_event_id", sa.BigInteger(), nullable=False),
        sa.Column("source_id", sa.BigInteger(), nullable=False),
        sa.Column("external_game_id", sa.Text(), nullable=False),
        sa.Column("external_play_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("play_event_external_id", name="pk_play_event_external_id"),
        sa.UniqueConstraint(
            "source_id",
            "external_game_id",
            "external_play_id",
            name="uq_play_event_external_id_source_game_play",
        ),
        sa.ForeignKeyConstraint(
            ["play_event_id"],
            ["core.play_event.play_event_id"],
            name="fk_play_event_external_id_play_event",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["meta.source.source_id"], name="fk_play_event_external_id_source"
        ),
        schema="core",
    )
    op.create_index(
        "ix_play_event_external_id_play_event_id",
        "play_event_external_id",
        ["play_event_id"],
        schema="core",
    )


def downgrade() -> None:
    """Remove external identities before their canonical events."""

    op.drop_index(
        "ix_play_event_external_id_play_event_id",
        table_name="play_event_external_id",
        schema="core",
    )
    op.drop_table("play_event_external_id", schema="core")
    for column in ("play_type", "defense_team_id", "possession_team_id"):
        op.drop_index(f"ix_play_event_{column}", table_name="play_event", schema="core")
    op.drop_table("play_event", schema="core")
