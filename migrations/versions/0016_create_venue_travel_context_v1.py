"""Canonical venue, team-season anchor, and Venue & Travel V1 tables.

Revision ID: f6b8c0d124e5
Revises: e5a7b9c013d4
"""

import sqlalchemy as sa
from alembic import op

revision = "f6b8c0d124e5"
down_revision = "e5a7b9c013d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # NFLverse already carries stadium_id in raw_payload.
    # Materialize it for explicit typed access without rewriting raw history.
    op.add_column(
        "nflverse_schedule",
        sa.Column(
            "stadium_id",
            sa.Text(),
            nullable=True,
        ),
        schema="raw",
    )

    op.execute(
        """
        UPDATE raw.nflverse_schedule
        SET stadium_id = NULLIF(
            raw_payload ->> 'stadium_id',
            ''
        )
        WHERE stadium_id IS NULL
        """
    )

    op.create_index(
        "ix_nflverse_schedule_stadium_id",
        "nflverse_schedule",
        ["stadium_id"],
        unique=False,
        schema="raw",
    )

    # ------------------------------------------------------------------
    # Canonical physical venue identity.
    # ------------------------------------------------------------------
    op.create_table(
        "venue",
        sa.Column(
            "venue_id",
            sa.BigInteger(),
            sa.Identity(),
            nullable=False,
        ),
        sa.Column(
            "canonical_name",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "latitude",
            sa.Double(),
            nullable=False,
        ),
        sa.Column(
            "longitude",
            sa.Double(),
            nullable=False,
        ),
        sa.Column(
            "elevation_m",
            sa.Double(),
            nullable=False,
        ),
        sa.Column(
            "iana_timezone",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "country_code",
            sa.String(length=2),
            nullable=False,
        ),
        sa.Column(
            "reference_source",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "reference_version",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "source_fingerprint",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text(
                "CURRENT_TIMESTAMP"
            ),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text(
                "CURRENT_TIMESTAMP"
            ),
        ),
        sa.PrimaryKeyConstraint(
            "venue_id",
            name="pk_venue",
        ),
        sa.CheckConstraint(
            "latitude >= -90.0 "
            "AND latitude <= 90.0",
            name="ck_venue_latitude",
        ),
        sa.CheckConstraint(
            "longitude >= -180.0 "
            "AND longitude <= 180.0",
            name="ck_venue_longitude",
        ),
        sa.CheckConstraint(
            "elevation_m > "
            "'-Infinity'::double precision "
            "AND elevation_m < "
            "'Infinity'::double precision",
            name="ck_venue_elevation_finite",
        ),
        sa.CheckConstraint(
            "btrim(canonical_name) <> ''",
            name="ck_venue_name_nonempty",
        ),
        sa.CheckConstraint(
            "btrim(iana_timezone) <> ''",
            name="ck_venue_timezone_nonempty",
        ),
        sa.CheckConstraint(
            "country_code = upper(country_code)",
            name="ck_venue_country_uppercase",
        ),
        schema="core",
    )

    op.create_table(
        "venue_external_id",
        sa.Column(
            "venue_external_id",
            sa.BigInteger(),
            sa.Identity(),
            nullable=False,
        ),
        sa.Column(
            "venue_id",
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
            "external_name",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text(
                "CURRENT_TIMESTAMP"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["venue_id"],
            ["core.venue.venue_id"],
            name=(
                "fk_venue_external_id_"
                "venue_id_venue"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["meta.source.source_id"],
            name=(
                "fk_venue_external_id_"
                "source_id_source"
            ),
        ),
        sa.PrimaryKeyConstraint(
            "venue_external_id",
            name="pk_venue_external_id",
        ),
        sa.UniqueConstraint(
            "source_id",
            "external_id",
            name=(
                "uq_venue_external_id_"
                "source_external"
            ),
        ),
        schema="core",
    )

    op.create_index(
        "ix_venue_external_id_venue_id",
        "venue_external_id",
        ["venue_id"],
        unique=False,
        schema="core",
    )

    # ------------------------------------------------------------------
    # One physical home anchor per team-season.
    #
    # V1 derivation:
    # unique stadium_id among canonical non-neutral home games.
    # ------------------------------------------------------------------
    op.create_table(
        "team_season_venue_anchor",
        sa.Column(
            "team_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "season",
            sa.SmallInteger(),
            nullable=False,
        ),
        sa.Column(
            "venue_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "derivation_method",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column(
            "home_games_observed",
            sa.SmallInteger(),
            nullable=False,
        ),
        sa.Column(
            "source_fingerprint",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text(
                "CURRENT_TIMESTAMP"
            ),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text(
                "CURRENT_TIMESTAMP"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["core.team.team_id"],
            name=(
                "fk_team_season_venue_anchor_"
                "team_id_team"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["venue_id"],
            ["core.venue.venue_id"],
            name=(
                "fk_team_season_venue_anchor_"
                "venue_id_venue"
            ),
        ),
        sa.PrimaryKeyConstraint(
            "team_id",
            "season",
            name="pk_team_season_venue_anchor",
        ),
        sa.CheckConstraint(
            "season >= 1920",
            name=(
                "ck_team_season_venue_anchor_"
                "season"
            ),
        ),
        sa.CheckConstraint(
            "home_games_observed > 0",
            name=(
                "ck_team_season_venue_anchor_"
                "games"
            ),
        ),
        schema="core",
    )

    op.create_index(
        "ix_team_season_venue_anchor_venue_id",
        "team_season_venue_anchor",
        ["venue_id"],
        unique=False,
        schema="core",
    )

    # ------------------------------------------------------------------
    # Game-level Venue Context V1.
    # ------------------------------------------------------------------
    op.create_table(
        "game_venue_context",
        sa.Column(
            "game_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "season",
            sa.SmallInteger(),
            nullable=False,
        ),
        sa.Column(
            "target_kickoff_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "feature_version",
            sa.String(length=32),
            nullable=False,
        ),
        sa.Column(
            "venue_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "venue_elevation_m",
            sa.Double(),
            nullable=False,
        ),
        sa.Column(
            "international_venue_flag",
            sa.Boolean(),
            nullable=False,
        ),
        sa.Column(
            "venue_source_fingerprint",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column(
            "source_fingerprint",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text(
                "CURRENT_TIMESTAMP"
            ),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text(
                "CURRENT_TIMESTAMP"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["game_id"],
            ["core.game.game_id"],
            name=(
                "fk_game_venue_context_"
                "game_id_game"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["venue_id"],
            ["core.venue.venue_id"],
            name=(
                "fk_game_venue_context_"
                "venue_id_venue"
            ),
        ),
        sa.PrimaryKeyConstraint(
            "game_id",
            "feature_version",
            name="pk_game_venue_context",
        ),
        sa.CheckConstraint(
            "venue_elevation_m > "
            "'-Infinity'::double precision "
            "AND venue_elevation_m < "
            "'Infinity'::double precision",
            name=(
                "ck_game_venue_context_"
                "elevation_finite"
            ),
        ),
        schema="features",
    )

    op.create_index(
        "ix_game_venue_context_season_version",
        "game_venue_context",
        ["season", "feature_version"],
        unique=False,
        schema="features",
    )

    # ------------------------------------------------------------------
    # Team-game Travel Context V1.
    # ------------------------------------------------------------------
    op.create_table(
        "team_game_travel_context",
        sa.Column(
            "game_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "team_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "opponent_team_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "is_home",
            sa.Boolean(),
            nullable=False,
        ),
        sa.Column(
            "season",
            sa.SmallInteger(),
            nullable=False,
        ),
        sa.Column(
            "target_kickoff_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "feature_version",
            sa.String(length=32),
            nullable=False,
        ),
        sa.Column(
            "anchor_venue_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "target_venue_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "distance_from_home_anchor_km",
            sa.Double(),
            nullable=False,
        ),
        sa.Column(
            "timezone_shift_from_home_anchor_hours",
            sa.Double(),
            nullable=False,
        ),
        sa.Column(
            "absolute_timezone_shift_from_home_anchor_hours",
            sa.Double(),
            nullable=False,
        ),
        sa.Column(
            "anchor_source_fingerprint",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column(
            "game_venue_source_fingerprint",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column(
            "source_fingerprint",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text(
                "CURRENT_TIMESTAMP"
            ),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text(
                "CURRENT_TIMESTAMP"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["game_id"],
            ["core.game.game_id"],
            name=(
                "fk_team_game_travel_context_"
                "game_id_game"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["core.team.team_id"],
            name=(
                "fk_team_game_travel_context_"
                "team_id_team"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["opponent_team_id"],
            ["core.team.team_id"],
            name=(
                "fk_team_game_travel_context_"
                "opponent_team_id_team"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["anchor_venue_id"],
            ["core.venue.venue_id"],
            name=(
                "fk_team_game_travel_context_"
                "anchor_venue_id_venue"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["target_venue_id"],
            ["core.venue.venue_id"],
            name=(
                "fk_team_game_travel_context_"
                "target_venue_id_venue"
            ),
        ),
        sa.PrimaryKeyConstraint(
            "game_id",
            "team_id",
            "feature_version",
            name="pk_team_game_travel_context",
        ),
        sa.CheckConstraint(
            "team_id <> opponent_team_id",
            name=(
                "ck_team_game_travel_context_"
                "opponent"
            ),
        ),
        sa.CheckConstraint(
            "distance_from_home_anchor_km >= 0 "
            "AND distance_from_home_anchor_km "
            "< 'Infinity'::double precision",
            name=(
                "ck_team_game_travel_context_"
                "distance"
            ),
        ),
        sa.CheckConstraint(
            "timezone_shift_from_home_anchor_hours "
            "> '-Infinity'::double precision "
            "AND "
            "timezone_shift_from_home_anchor_hours "
            "< 'Infinity'::double precision",
            name=(
                "ck_team_game_travel_context_"
                "timezone_shift"
            ),
        ),
        sa.CheckConstraint(
            "absolute_timezone_shift_from_home_anchor_hours "
            ">= 0 "
            "AND "
            "absolute_timezone_shift_from_home_anchor_hours "
            "= abs("
            "timezone_shift_from_home_anchor_hours"
            ")",
            name=(
                "ck_team_game_travel_context_"
                "absolute_timezone_shift"
            ),
        ),
        schema="features",
    )

    op.create_index(
        "ix_team_game_travel_context_team_version_kickoff",
        "team_game_travel_context",
        [
            "team_id",
            "feature_version",
            "target_kickoff_at",
        ],
        unique=False,
        schema="features",
    )

    op.create_index(
        "ix_team_game_travel_context_season_version",
        "team_game_travel_context",
        [
            "season",
            "feature_version",
        ],
        unique=False,
        schema="features",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_team_game_travel_context_season_version",
        table_name="team_game_travel_context",
        schema="features",
    )

    op.drop_index(
        "ix_team_game_travel_context_team_version_kickoff",
        table_name="team_game_travel_context",
        schema="features",
    )

    op.drop_table(
        "team_game_travel_context",
        schema="features",
    )

    op.drop_index(
        "ix_game_venue_context_season_version",
        table_name="game_venue_context",
        schema="features",
    )

    op.drop_table(
        "game_venue_context",
        schema="features",
    )

    op.drop_index(
        "ix_team_season_venue_anchor_venue_id",
        table_name="team_season_venue_anchor",
        schema="core",
    )

    op.drop_table(
        "team_season_venue_anchor",
        schema="core",
    )

    op.drop_index(
        "ix_venue_external_id_venue_id",
        table_name="venue_external_id",
        schema="core",
    )

    op.drop_table(
        "venue_external_id",
        schema="core",
    )

    op.drop_table(
        "venue",
        schema="core",
    )

    op.drop_index(
        "ix_nflverse_schedule_stadium_id",
        table_name="nflverse_schedule",
        schema="raw",
    )

    op.drop_column(
        "nflverse_schedule",
        "stadium_id",
        schema="raw",
    )