"""Persist immutable prospective prediction publications.

Revision ID: 6c82e9a413f0
Revises: 4bf83ca1d725
"""

import sqlalchemy as sa
from alembic import op

revision = "6c82e9a413f0"
down_revision = "4bf83ca1d725"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.schema.CreateSchema("predictions"))
    op.create_table(
        "prospective_prediction_ledger",
        sa.Column("publication_key", sa.String(64), nullable=False),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("core.game.game_id"), nullable=False),
        *(
            sa.Column(field, sa.Text(), nullable=False)
            for field in (
                "model_name",
                "model_version",
                "feature_set_version",
                "target_name",
            )
        ),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("week", sa.Integer(), nullable=False),
        *(
            sa.Column(field, sa.DateTime(timezone=True), nullable=False)
            for field in (
                "kickoff_at",
                "information_cutoff_at",
                "prediction_generated_at",
            )
        ),
        sa.Column("predicted_value", sa.Double(), nullable=False),
        sa.Column("model_artifact_sha256", sa.String(64), nullable=False),
        *(
            sa.Column(field, sa.Text(), nullable=False)
            for field in (
                "training_fingerprint",
                "target_fingerprint",
                "generator",
                "schema_version",
            )
        ),
        sa.Column(
            "published_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.PrimaryKeyConstraint("publication_key", name="pk_prospective_prediction_ledger"),
        sa.CheckConstraint("publication_key ~ '^[0-9a-f]{64}$'", name="ck_prediction_ledger_key"),
        sa.CheckConstraint(
            "game_id > 0 AND season > 0 AND week > 0", name="ck_prediction_ledger_positive_ids"
        ),
        sa.CheckConstraint(
            "information_cutoff_at < kickoff_at AND "
            "information_cutoff_at <= prediction_generated_at AND "
            "prediction_generated_at <= kickoff_at",
            name="ck_prediction_ledger_clocks",
        ),
        sa.CheckConstraint(
            "predicted_value > '-Infinity'::double precision AND "
            "predicted_value < 'Infinity'::double precision",
            name="ck_prediction_ledger_finite",
        ),
        sa.CheckConstraint(
            "model_artifact_sha256 ~ '^[0-9a-fA-F]{64}$'", name="ck_prediction_ledger_artifact_hash"
        ),
        sa.CheckConstraint(
            "schema_version = 'prospective_prediction_ledger_v1'",
            name="ck_prediction_ledger_schema",
        ),
        *(
            sa.CheckConstraint(f"length(btrim({field})) > 0", name=f"ck_prediction_ledger_{field}")
            for field in (
                "model_name",
                "model_version",
                "feature_set_version",
                "target_name",
                "training_fingerprint",
                "target_fingerprint",
                "generator",
            )
        ),
        schema="predictions",
    )


def downgrade():
    op.drop_table("prospective_prediction_ledger", schema="predictions")
    op.execute(sa.schema.DropSchema("predictions"))
