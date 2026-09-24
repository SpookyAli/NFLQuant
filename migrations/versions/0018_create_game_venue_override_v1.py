"""Create canonical game venue override table.

Revision ID: 18c0e2f346a7
Revises: 07c9d1e235f6
"""

import sqlalchemy as sa
from alembic import op

revision = "18c0e2f346a7"
down_revision = "07c9d1e235f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create canonical source-game venue correction storage."""

    op.create_table(
        "game_venue_override",
        sa.Column(
            "game_venue_override_id",
            sa.BigInteger(),
            sa.Identity(),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "source_game_id",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "venue_id",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "reason_code",
            sa.String(length=64),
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
        sa.ForeignKeyConstraint(
            [
                "source_id",
            ],
            [
                "meta.source.source_id",
            ],
            name=(
                "fk_game_venue_override_"
                "source_id_source"
            ),
        ),
        sa.ForeignKeyConstraint(
            [
                "venue_id",
            ],
            [
                "core.venue.venue_id",
            ],
            name=(
                "fk_game_venue_override_"
                "venue_id_venue"
            ),
        ),
        sa.ForeignKeyConstraint(
            [
                "source_id",
                "source_game_id",
            ],
            [
                "core.game_external_id.source_id",
                "core.game_external_id.external_id",
            ],
            name=(
                "fk_game_venue_override_"
                "source_game_external_id"
            ),
        ),
        sa.PrimaryKeyConstraint(
            "game_venue_override_id",
            name="pk_game_venue_override",
        ),
        sa.UniqueConstraint(
            "source_id",
            "source_game_id",
            name=(
                "uq_game_venue_override_"
                "source_game"
            ),
        ),
        sa.CheckConstraint(
            "btrim(source_game_id) <> ''",
            name=(
                "ck_game_venue_override_"
                "source_game_id_nonempty"
            ),
        ),
        sa.CheckConstraint(
            "btrim(reason_code) <> ''",
            name=(
                "ck_game_venue_override_"
                "reason_code_nonempty"
            ),
        ),
        sa.CheckConstraint(
            "btrim(reference_source) <> ''",
            name=(
                "ck_game_venue_override_"
                "reference_source_nonempty"
            ),
        ),
        sa.CheckConstraint(
            "btrim(reference_version) <> ''",
            name=(
                "ck_game_venue_override_"
                "reference_version_nonempty"
            ),
        ),
        sa.CheckConstraint(
            (
                "source_fingerprint ~ "
                "'^[0-9a-f]{64}$'"
            ),
            name=(
                "ck_game_venue_override_"
                "fingerprint_format"
            ),
        ),
        schema="core",
    )

    op.create_index(
        "ix_game_venue_override_venue_id",
        "game_venue_override",
        [
            "venue_id",
        ],
        unique=False,
        schema="core",
    )


def downgrade() -> None:
    """Drop canonical game venue override storage."""

    op.drop_index(
        "ix_game_venue_override_venue_id",
        table_name="game_venue_override",
        schema="core",
    )

    op.drop_table(
        "game_venue_override",
        schema="core",
    )