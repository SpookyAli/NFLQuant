"""Integrated Team Game Pregame Context V1.

Revision ID: 29d1f30457b8
Revises: 18c0e2f346a7
"""

import sqlalchemy as sa
from alembic import op

revision = "29d1f30457b8"
down_revision = "18c0e2f346a7"
branch_labels = None
depends_on = None

AVAILABILITY = (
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
QB_COUNTS = (
    "qb1_prior_team_games",
    "qb1_prior_season_games",
    "qb1_consecutive_team_games",
    "team_qb1_changes_season_prior",
)
TRAVEL = (
    "distance_from_home_anchor_km",
    "timezone_shift_from_home_anchor_hours",
    "absolute_timezone_shift_from_home_anchor_hours",
)


def upgrade():
    op.create_table(
        "team_game_pregame_context",
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("core.game.game_id"), nullable=False),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("core.team.team_id"), nullable=False),
        sa.Column(
            "opponent_team_id", sa.BigInteger(), sa.ForeignKey("core.team.team_id"), nullable=False
        ),
        sa.Column("is_home", sa.Boolean(), nullable=False),
        sa.Column("season", sa.SmallInteger(), nullable=False),
        sa.Column("target_kickoff_at", sa.DateTime(timezone=True), nullable=False),
        *(
            sa.Column(f, sa.String(32), nullable=False)
            for f in (
                "feature_version",
                "qb_context_feature_version",
                "availability_feature_version",
                "rest_context_feature_version",
                "travel_context_feature_version",
                "game_venue_feature_version",
            )
        ),
        sa.Column("qb1_player_id", sa.BigInteger(), sa.ForeignKey("core.player.player_id")),
        sa.Column("qb1_resolution_status", sa.Text(), nullable=False),
        sa.Column("qb1_candidate_count", sa.Integer(), nullable=False),
        sa.Column("availability_coverage_status", sa.Text(), nullable=False),
        sa.Column("availability_source_time_basis", sa.Text(), nullable=False),
        *(
            sa.Column(f, sa.BigInteger(), sa.ForeignKey("core.venue.venue_id"), nullable=False)
            for f in ("anchor_venue_id", "target_venue_id")
        ),
        sa.Column("qb1_changed_from_previous_game", sa.SmallInteger()),
        *(
            sa.Column(f, sa.Integer(), nullable=f != "team_qb1_changes_season_prior")
            for f in QB_COUNTS
        ),
        sa.Column("qb1_season_share_prior", sa.Double()),
        *(sa.Column(f, sa.Integer()) for f in AVAILABILITY),
        sa.Column("rest_hours_since_previous_kickoff", sa.Double()),
        sa.Column("short_rest_flag", sa.Boolean()),
        sa.Column("extended_rest_flag", sa.Boolean()),
        sa.Column("games_in_prior_14_days", sa.Integer(), nullable=False),
        sa.Column("games_in_prior_21_days", sa.Integer(), nullable=False),
        *(sa.Column(f, sa.Double(), nullable=False) for f in TRAVEL),
        *(
            sa.Column(f, sa.String(64), nullable=False)
            for f in (
                "qb_source_fingerprint",
                "availability_source_fingerprint",
                "rest_source_fingerprint",
                "travel_source_fingerprint",
                "game_venue_source_fingerprint",
                "source_fingerprint",
            )
        ),
        *(
            sa.Column(
                f,
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            )
            for f in ("created_at", "updated_at")
        ),
        sa.PrimaryKeyConstraint("game_id", "team_id", "feature_version"),
        sa.CheckConstraint("team_id <> opponent_team_id", name="ck_pregame_context_opponent"),
        sa.CheckConstraint("season >= 2018", name="ck_pregame_context_season"),
        sa.CheckConstraint(
            "(qb1_resolution_status = 'resolved' AND qb1_candidate_count = 1 "
            "AND qb1_player_id IS NOT NULL) OR "
            "(qb1_resolution_status = 'missing' AND qb1_candidate_count = 0 "
            "AND qb1_player_id IS NULL) OR "
            "(qb1_resolution_status = 'ambiguous' AND qb1_candidate_count > 1 "
            "AND qb1_player_id IS NULL)",
            name="ck_pregame_context_qb_resolution",
        ),
        sa.CheckConstraint(
            "qb1_changed_from_previous_game IN (0, 1)", name="ck_pregame_context_qb_changed"
        ),
        sa.CheckConstraint(
            "qb1_season_share_prior BETWEEN 0 AND 1", name="ck_pregame_context_qb_share"
        ),
        *(
            sa.CheckConstraint(f"{f} >= 0", name=f"ck_pregame_count_{i}")
            for i, f in enumerate(
                (*QB_COUNTS, *AVAILABILITY, "games_in_prior_14_days", "games_in_prior_21_days")
            )
        ),
        sa.CheckConstraint(
            "availability_coverage_status IN ('present', 'missing_source', "
            "'no_eligible_pregame_rows')",
            name="ck_pregame_context_coverage",
        ),
        sa.CheckConstraint(
            "availability_source_time_basis IN ('source_modified', 'observed_at', "
            "'week_aligned_backfill', 'missing_source')",
            name="ck_pregame_context_time_basis",
        ),
        sa.CheckConstraint(
            "(availability_coverage_status = 'missing_source') = "
            "(availability_source_time_basis = 'missing_source')",
            name="ck_pregame_context_coverage_basis",
        ),
        sa.CheckConstraint(
            "(availability_coverage_status = 'present' AND "
            + " AND ".join(f"{f} IS NOT NULL" for f in AVAILABILITY)
            + ") OR (availability_coverage_status <> 'present' AND "
            + " AND ".join(f"{f} IS NULL" for f in AVAILABILITY)
            + ")",
            name="ck_pregame_context_availability_nulls",
        ),
        sa.CheckConstraint(
            "rest_hours_since_previous_kickoff > 0 AND "
            "rest_hours_since_previous_kickoff < 'Infinity'::double precision",
            name="ck_pregame_context_rest_hours",
        ),
        sa.CheckConstraint(
            "games_in_prior_21_days >= games_in_prior_14_days",
            name="ck_pregame_context_rest_counts",
        ),
        sa.CheckConstraint(
            "distance_from_home_anchor_km >= 0 AND "
            "distance_from_home_anchor_km < 'Infinity'::double precision",
            name="ck_pregame_context_distance",
        ),
        sa.CheckConstraint(
            "timezone_shift_from_home_anchor_hours > '-Infinity'::double precision AND "
            "timezone_shift_from_home_anchor_hours < 'Infinity'::double precision",
            name="ck_pregame_context_timezone",
        ),
        sa.CheckConstraint(
            "absolute_timezone_shift_from_home_anchor_hours >= 0 AND "
            "absolute_timezone_shift_from_home_anchor_hours = "
            "abs(timezone_shift_from_home_anchor_hours)",
            name="ck_pregame_context_abs_timezone",
        ),
        schema="features",
    )
    op.create_index(
        "ix_pregame_context_season_version",
        "team_game_pregame_context",
        ["season", "feature_version"],
        schema="features",
    )
    op.create_index(
        "ix_pregame_context_team_version_kickoff",
        "team_game_pregame_context",
        ["team_id", "feature_version", "target_kickoff_at"],
        schema="features",
    )


def downgrade():
    for name in ("ix_pregame_context_team_version_kickoff", "ix_pregame_context_season_version"):
        op.drop_index(name, table_name="team_game_pregame_context", schema="features")
    op.drop_table("team_game_pregame_context", schema="features")
