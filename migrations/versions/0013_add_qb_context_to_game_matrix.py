"""Nullable QB context extension of the existing shared matrix table.

Revision ID: c9e3f5a701b2
Revises: b8d2e4f690a1
"""

import sqlalchemy as sa
from alembic import op

revision = "c9e3f5a701b2"
down_revision = "b8d2e4f690a1"
branch_labels = None
depends_on = None

# Immutable migration definitions; do not import evolving application contracts.
QB_FIELDS = (
    "qb1_changed_from_previous_game",
    "qb1_prior_team_games",
    "qb1_prior_season_games",
    "qb1_consecutive_team_games",
    "team_qb1_changes_season_prior",
    "qb1_season_share_prior",
)
PROVENANCE = (
    "qb_context_feature_version",
    "home_qb_source_fingerprint",
    "away_qb_source_fingerprint",
    "qb_source_max_updated_at",
)


def upgrade():
    for side in ("home", "away"):
        for field in QB_FIELDS:
            column = f"{side}_{field}"
            if field == "qb1_changed_from_previous_game":
                kind, rule = sa.SmallInteger(), f"{column} IN (0, 1)"
            elif field == "qb1_season_share_prior":
                kind, rule = sa.Double(), f"{column} BETWEEN 0 AND 1"
            else:
                kind, rule = sa.Integer(), f"{column} >= 0"
            op.add_column(
                "game_feature_matrix", sa.Column(column, kind, nullable=True), schema="models"
            )
            op.create_check_constraint(
                f"ck_matrix_{column}",
                "game_feature_matrix",
                f"{column} IS NULL OR ({rule})",
                schema="models",
            )
    for field in PROVENANCE:
        kind = (
            sa.DateTime(timezone=True)
            if field.endswith("updated_at")
            else sa.String(32 if field.endswith("version") else 64)
        )
        op.add_column("game_feature_matrix", sa.Column(field, kind, nullable=True), schema="models")


def downgrade():
    for field in reversed(PROVENANCE):
        op.drop_column("game_feature_matrix", field, schema="models")
    for side in ("away", "home"):
        for field in reversed(QB_FIELDS):
            column = f"{side}_{field}"
            op.drop_constraint(
                f"ck_matrix_{column}", "game_feature_matrix", type_="check", schema="models"
            )
            op.drop_column("game_feature_matrix", column, schema="models")
