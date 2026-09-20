"""Minimal player identity, two raw depth-chart eras, and QB1 context.

Revision ID: b8d2e4f690a1
Revises: a3a6377a19d8
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b8d2e4f690a1"
down_revision = "a3a6377a19d8"
branch_labels = None
depends_on = None


def clock(name):
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("CURRENT_TIMESTAMP"),
    )


def upgrade():
    op.create_table(
        "player",
        sa.Column("player_id", sa.BigInteger(), sa.Identity(), primary_key=True),
        clock("created_at"),
        schema="core",
    )
    op.create_table(
        "player_external_id",
        sa.Column("player_external_id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "player_id", sa.BigInteger(), sa.ForeignKey("core.player.player_id"), nullable=False
        ),
        sa.Column("namespace", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        clock("created_at"),
        sa.UniqueConstraint("namespace", "external_id", name="uq_player_namespace_external_id"),
        sa.CheckConstraint("namespace IN ('gsis', 'espn')", name="ck_player_namespace"),
        sa.CheckConstraint("length(trim(external_id)) > 0", name="ck_player_external_nonempty"),
        schema="core",
    )
    op.create_index("ix_player_external_player", "player_external_id", ["player_id"], schema="core")
    for era, fields in (
        (
            "weekly",
            (
                "club_code",
                "game_type",
                "depth_team",
                "formation",
                "gsis_id",
                "espn_id",
                "position",
                "depth_position",
                "full_name",
            ),
        ),
        (
            "snapshot",
            (
                "team",
                "player_name",
                "espn_id",
                "gsis_id",
                "pos_grp_id",
                "pos_grp",
                "pos_id",
                "pos_name",
                "pos_abb",
            ),
        ),
    ):
        era_columns = (
            [
                sa.Column("season", sa.SmallInteger(), nullable=False),
                sa.Column("week", sa.SmallInteger(), nullable=True),
            ]
            if era == "weekly"
            else [
                sa.Column("snapshot_at", sa.DateTime(timezone=True), nullable=False),
                sa.Column("pos_rank", sa.Integer()),
                sa.Column("pos_slot", sa.Integer(), nullable=True),
            ]
        )
        table = f"nflverse_depth_chart_{era}"
        op.create_table(
            table,
            sa.Column("raw_depth_chart_id", sa.BigInteger(), sa.Identity(), primary_key=True),
            sa.Column("source_partition_season", sa.SmallInteger(), nullable=False),
            *era_columns,
            *(sa.Column(f, sa.Text(), nullable=f not in ("club_code", "team")) for f in fields),
            sa.Column(
                "ingestion_run_id",
                sa.BigInteger(),
                sa.ForeignKey("meta.ingestion_run.ingestion_run_id"),
                nullable=False,
            ),
            sa.Column(
                "source_id", sa.BigInteger(), sa.ForeignKey("meta.source.source_id"), nullable=False
            ),
            sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
            clock("ingested_at"),
            sa.Column("source_record_hash", sa.String(64), nullable=False),
            sa.Column("raw_payload", postgresql.JSONB(), nullable=False),
            sa.UniqueConstraint(
                "source_id",
                "source_partition_season",
                "source_record_hash",
                name=f"uq_depth_{era}_version",
            ),
            sa.CheckConstraint(
                "source_partition_season <= 2024 AND season = source_partition_season"
                if era == "weekly"
                else "source_partition_season >= 2025",
                name=f"ck_depth_{era}_era",
            ),
            schema="raw",
        )
        op.create_index(
            f"ix_depth_{era}_lookup",
            table,
            ["season", "week", "club_code"] if era == "weekly" else ["team", "snapshot_at"],
            schema="raw",
        )
        op.create_index(f"ix_depth_{era}_run", table, ["ingestion_run_id"], schema="raw")
    op.create_table(
        "team_game_qb_context",
        sa.Column("team_game_qb_context_id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("core.game.game_id"), nullable=False),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("core.team.team_id"), nullable=False),
        sa.Column(
            "opponent_team_id", sa.BigInteger(), sa.ForeignKey("core.team.team_id"), nullable=False
        ),
        sa.Column("is_home", sa.Boolean(), nullable=False),
        sa.Column("target_kickoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("feature_version", sa.String(32), nullable=False),
        sa.Column("qb1_player_id", sa.BigInteger(), sa.ForeignKey("core.player.player_id")),
        sa.Column("qb1_resolution_status", sa.Text(), nullable=False),
        sa.Column("qb1_candidate_count", sa.Integer(), nullable=False),
        sa.Column("source_era", sa.Text(), nullable=False),
        sa.Column("source_partition_season", sa.SmallInteger(), nullable=False),
        sa.Column("source_snapshot_at", sa.DateTime(timezone=True)),
        sa.Column("source_history_rows", sa.Integer(), nullable=False),
        sa.Column("source_slice_rows", sa.Integer(), nullable=False),
        sa.Column("source_max_observed_at", sa.DateTime(timezone=True)),
        sa.Column("source_fingerprint", sa.String(64), nullable=False),
        sa.Column("qb1_changed_from_previous_game", sa.SmallInteger()),
        *(
            sa.Column(f, sa.Integer(), nullable=f != "team_qb1_changes_season_prior")
            for f in (
                "qb1_prior_team_games",
                "qb1_prior_season_games",
                "qb1_consecutive_team_games",
                "team_qb1_changes_season_prior",
            )
        ),
        sa.Column("qb1_season_share_prior", sa.Double()),
        clock("created_at"),
        clock("updated_at"),
        sa.UniqueConstraint("game_id", "team_id", "feature_version", name="uq_qb_context_key"),
        sa.CheckConstraint("team_id <> opponent_team_id", name="ck_qb_context_opponent"),
        sa.CheckConstraint("source_era IN ('weekly', 'snapshot')", name="ck_qb_context_era"),
        sa.CheckConstraint(
            "source_snapshot_at IS NULL OR source_snapshot_at < target_kickoff_at",
            name="ck_qb_context_asof",
        ),
        sa.CheckConstraint(
            """(source_era = 'weekly' AND source_partition_season <= 2024
                               AND source_snapshot_at IS NULL)
                            OR (source_era = 'snapshot' AND source_partition_season >= 2025)""",
            name="ck_qb_context_era_partition",
        ),
        sa.CheckConstraint(
            """(qb1_resolution_status = 'resolved' AND qb1_candidate_count = 1
                                  AND qb1_player_id IS NOT NULL)
                            OR (qb1_resolution_status = 'missing' AND qb1_candidate_count = 0
                                  AND qb1_player_id IS NULL)
                            OR (qb1_resolution_status = 'ambiguous' AND qb1_candidate_count > 1
                                  AND qb1_player_id IS NULL)""",
            name="ck_qb_context_resolution",
        ),
        sa.CheckConstraint(
            "qb1_changed_from_previous_game IN (0, 1)", name="ck_qb_context_changed"
        ),
        sa.CheckConstraint("qb1_season_share_prior BETWEEN 0 AND 1", name="ck_qb_context_share"),
        *(
            sa.CheckConstraint(f"{f} >= 0", name=f"ck_qb_{f}")
            for f in (
                "source_history_rows",
                "source_slice_rows",
                "qb1_prior_team_games",
                "qb1_prior_season_games",
                "qb1_consecutive_team_games",
                "team_qb1_changes_season_prior",
            )
        ),
        schema="features",
    )
    op.create_index(
        "ix_qb_context_team_kickoff",
        "team_game_qb_context",
        ["team_id", "target_kickoff_at"],
        schema="features",
    )
    op.create_index(
        "ix_qb_context_version_kickoff",
        "team_game_qb_context",
        ["feature_version", "target_kickoff_at"],
        schema="features",
    )


def downgrade():
    for name in ("ix_qb_context_version_kickoff", "ix_qb_context_team_kickoff"):
        op.drop_index(name, table_name="team_game_qb_context", schema="features")
    op.drop_table("team_game_qb_context", schema="features")
    for era in ("snapshot", "weekly"):
        table = f"nflverse_depth_chart_{era}"
        for suffix in ("run", "lookup"):
            op.drop_index(f"ix_depth_{era}_{suffix}", table_name=table, schema="raw")
        op.drop_table(table, schema="raw")
    op.drop_index("ix_player_external_player", table_name="player_external_id", schema="core")
    op.drop_table("player_external_id", schema="core")
    op.drop_table("player", schema="core")
