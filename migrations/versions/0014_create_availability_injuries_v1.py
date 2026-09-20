"""Injury source versions and canonical player/team availability.

Revision ID: d4f6a8b902c3
Revises: c9e3f5a701b2
"""

import sqlalchemy as sa
from alembic import op

revision = "d4f6a8b902c3"
down_revision = "c9e3f5a701b2"
branch_labels = None
depends_on = None

# Immutable migration contract, intentionally independent of application imports.
PREDICTORS = (
    "listed_player_count",
    "report_status_known_count",
    "report_out_count",
    "report_doubtful_count",
    "report_questionable_count",
    "practice_status_known_count",
    "practice_dnp_count",
    "practice_limited_count",
    "practice_full_count",
)
STATE = (
    "report_primary_injury",
    "report_secondary_injury",
    "report_status",
    "practice_primary_injury",
    "practice_secondary_injury",
    "practice_status",
)


def clock(name):
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("CURRENT_TIMESTAMP"),
    )


def fk(name, target):
    return sa.Column(name, sa.BigInteger(), sa.ForeignKey(target), nullable=False)


def base():
    return [
        fk("game_id", "core.game.game_id"),
        fk("team_id", "core.team.team_id"),
        fk("opponent_team_id", "core.team.team_id"),
        sa.Column("is_home", sa.Boolean(), nullable=False),
        sa.Column("target_kickoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("feature_version", sa.String(32), nullable=False),
        sa.Column("source_time_basis", sa.Text(), nullable=False),
        sa.Column("source_fingerprint", sa.String(64), nullable=False),
        clock("created_at"),
        clock("updated_at"),
    ]


def upgrade():
    op.create_table(
        "nflverse_injury_report",
        sa.Column("raw_injury_report_id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("source_partition_season", sa.SmallInteger(), nullable=False),
        sa.Column("season", sa.SmallInteger(), nullable=False),
        sa.Column("week", sa.SmallInteger(), nullable=False),
        *(
            sa.Column(k, sa.Text(), nullable=k not in {"team", "game_type", "gsis_id"})
            for k in (
                "season_type",
                "game_type",
                "team",
                "gsis_id",
                "position",
                "full_name",
                "first_name",
                "last_name",
                *STATE,
            )
        ),
        sa.Column("date_modified", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_schema_era", sa.Text(), nullable=False),
        sa.Column("source_record_hash", sa.String(64), nullable=False),
        sa.Column("first_observed_at", sa.DateTime(timezone=True), nullable=False),
        clock("ingested_at"),
        fk("source_id", "meta.source.source_id"),
        fk("ingestion_run_id", "meta.ingestion_run.ingestion_run_id"),
        sa.UniqueConstraint(
            "source_partition_season", "source_record_hash", name="uq_injury_semantic_version"
        ),
        sa.CheckConstraint(
            "season = source_partition_season AND season >= 2018 AND week > 0",
            name="ck_injury_partition",
        ),
        sa.CheckConstraint(
            "game_type IN ('REG', 'WC', 'DIV', 'CON', 'SB')", name="ck_injury_game_type"
        ),
        sa.CheckConstraint(
            """
            (season BETWEEN 2018 AND 2020 AND source_schema_era = '2018_2020'
             AND date_modified IS NOT NULL AND season_type IS NULL)
            OR (season BETWEEN 2021 AND 2024 AND source_schema_era = '2021_2024'
             AND date_modified IS NOT NULL AND season_type IS NULL)
            OR (season >= 2025 AND source_schema_era = '2025_plus' AND date_modified IS NULL
             AND season_type IS NOT NULL
             AND season_type = CASE WHEN game_type = 'REG' THEN 'REG' ELSE 'POST' END)
        """,
            name="ck_injury_schema_era",
        ),
        schema="raw",
    )
    op.create_index(
        "ix_injury_slice",
        "nflverse_injury_report",
        ["season", "week", "game_type", "team"],
        schema="raw",
    )
    op.create_index("ix_injury_run", "nflverse_injury_report", ["ingestion_run_id"], schema="raw")
    op.create_table(
        "player_game_availability",
        *base(),
        fk("player_id", "core.player.player_id"),
        sa.Column("gsis_id", sa.Text(), nullable=False),
        sa.Column("canonical_position", sa.Text()),
        *(sa.Column(k, sa.Text()) for k in STATE),
        sa.Column("source_partition_season", sa.SmallInteger(), nullable=False),
        sa.Column("source_modified_at", sa.DateTime(timezone=True)),
        sa.Column("source_first_observed_at", sa.DateTime(timezone=True)),
        sa.Column("source_record_hash", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint("game_id", "team_id", "player_id", "feature_version"),
        sa.ForeignKeyConstraint(
            ["source_partition_season", "source_record_hash"],
            [
                "raw.nflverse_injury_report.source_partition_season",
                "raw.nflverse_injury_report.source_record_hash",
            ],
            name="fk_availability_raw_version",
        ),
        sa.CheckConstraint("team_id <> opponent_team_id", name="ck_player_availability_opponent"),
        sa.CheckConstraint(
            "report_status IN ('out','questionable','doubtful','note')",
            name="ck_player_availability_report",
        ),
        sa.CheckConstraint(
            "practice_status IN ('did_not_participate','limited','full','note')",
            name="ck_player_availability_practice",
        ),
        sa.CheckConstraint(
            """
            (source_time_basis = 'source_modified' AND source_partition_season <= 2024
             AND source_modified_at IS NOT NULL AND source_modified_at < target_kickoff_at)
            OR (source_time_basis = 'observed_at' AND source_partition_season >= 2025
             AND source_first_observed_at IS NOT NULL
             AND source_first_observed_at < target_kickoff_at AND source_modified_at IS NULL)
            OR (source_time_basis = 'week_aligned_backfill' AND source_partition_season >= 2025
             AND source_modified_at IS NULL)
        """,
            name="ck_player_availability_time",
        ),
        schema="features",
    )
    op.create_table(
        "team_game_availability",
        *base(),
        sa.Column("coverage_status", sa.Text(), nullable=False),
        *(sa.Column(k, sa.Integer()) for k in PREDICTORS),
        *(
            sa.Column(k, sa.Integer(), nullable=False)
            for k in (
                "report_note_count",
                "practice_note_count",
                "source_rows",
                "selected_player_rows",
            )
        ),
        sa.Column("source_feature_version", sa.String(32), nullable=False),
        sa.Column("source_schema_era", sa.Text(), nullable=False),
        sa.Column("source_max_time", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("game_id", "team_id", "feature_version"),
        sa.CheckConstraint("team_id <> opponent_team_id", name="ck_team_availability_opponent"),
        sa.CheckConstraint(
            "source_time_basis IN ('source_modified', 'observed_at', "
            "'week_aligned_backfill', 'missing_source')",
            name="ck_team_availability_basis",
        ),
        sa.CheckConstraint(
            "(coverage_status = 'present' AND selected_player_rows > 0 AND "
            + " AND ".join(f"{k} IS NOT NULL" for k in PREDICTORS)
            + ") OR "
            "(coverage_status IN ('missing_source','no_eligible_pregame_rows') "
            "AND selected_player_rows = 0 AND "
            + " AND ".join(f"{k} IS NULL" for k in PREDICTORS)
            + ")",
            name="ck_team_availability_nulls",
        ),
        sa.CheckConstraint(
            "(coverage_status = 'missing_source' AND source_rows = 0 "
            "AND source_time_basis = 'missing_source') OR "
            "(coverage_status <> 'missing_source' AND source_rows > 0 "
            "AND source_time_basis <> 'missing_source')",
            name="ck_team_availability_coverage",
        ),
        sa.CheckConstraint(
            "listed_player_count = selected_player_rows", name="ck_team_availability_listed"
        ),
        sa.CheckConstraint(
            "report_status_known_count = report_out_count + report_doubtful_count "
            "+ report_questionable_count + report_note_count",
            name="ck_team_availability_report_sum",
        ),
        sa.CheckConstraint(
            "practice_status_known_count = practice_dnp_count + "
            "practice_limited_count + practice_full_count + practice_note_count",
            name="ck_team_availability_practice_sum",
        ),
        sa.CheckConstraint(
            "report_status_known_count <= listed_player_count AND "
            "practice_status_known_count <= listed_player_count",
            name="ck_team_availability_known",
        ),
        *(
            sa.CheckConstraint(f"{k} >= 0", name=f"ck_availability_{k}")
            for k in (
                *PREDICTORS,
                "report_note_count",
                "practice_note_count",
                "source_rows",
                "selected_player_rows",
            )
        ),
        schema="features",
    )


def downgrade():
    op.drop_table("team_game_availability", schema="features")
    op.drop_table("player_game_availability", schema="features")
    op.drop_index("ix_injury_run", table_name="nflverse_injury_report", schema="raw")
    op.drop_index("ix_injury_slice", table_name="nflverse_injury_report", schema="raw")
    op.drop_table("nflverse_injury_report", schema="raw")
