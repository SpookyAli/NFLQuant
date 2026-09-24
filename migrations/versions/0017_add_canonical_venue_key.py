"""Add immutable canonical venue keys.

Revision ID: 07c9d1e235f6
Revises: f6b8c0d124e5
"""

import sqlalchemy as sa
from alembic import op

revision = "07c9d1e235f6"
down_revision = "f6b8c0d124e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "venue",
        sa.Column(
            "venue_key",
            sa.Text(),
            nullable=True,
        ),
        schema="core",
    )

    op.execute(
        """
        WITH venue_keys (
            external_id,
            venue_key
        ) AS (
            VALUES
                ('ATL97', 'venue_000001'),
                ('BAL00', 'venue_000002'),
                ('BOS00', 'venue_000003'),
                ('BUF00', 'venue_000004'),
                ('CAR00', 'venue_000005'),
                ('CHI98', 'venue_000006'),
                ('CIN00', 'venue_000007'),
                ('CLE00', 'venue_000008'),
                ('DAL00', 'venue_000009'),
                ('DEN00', 'venue_000010'),
                ('DET00', 'venue_000011'),
                ('FRA00', 'venue_000012'),
                ('GER00', 'venue_000013'),
                ('GNB00', 'venue_000014'),
                ('HOU00', 'venue_000015'),
                ('IND00', 'venue_000016'),
                ('JAX00', 'venue_000017'),
                ('KAN00', 'venue_000018'),
                ('LAX01', 'venue_000019'),
                ('LAX97', 'venue_000020'),
                ('LAX99', 'venue_000021'),
                ('LON00', 'venue_000022'),
                ('LON02', 'venue_000023'),
                ('MEX00', 'venue_000024'),
                ('MIA00', 'venue_000025'),
                ('MIN01', 'venue_000026'),
                ('NAS00', 'venue_000027'),
                ('NOR00', 'venue_000028'),
                ('NYC01', 'venue_000029'),
                ('OAK00', 'venue_000030'),
                ('PHI00', 'venue_000031'),
                ('PHO00', 'venue_000032'),
                ('PIT00', 'venue_000033'),
                ('SAO00', 'venue_000034'),
                ('SEA00', 'venue_000035'),
                ('SFO01', 'venue_000036'),
                ('TAM00', 'venue_000037'),
                ('VEG00', 'venue_000038'),
                ('WAS00', 'venue_000039')
        )
        UPDATE core.venue AS venue
        SET venue_key = venue_keys.venue_key
        FROM venue_keys
        JOIN meta.source AS source
          ON source.source_code = 'nflverse'
        JOIN core.venue_external_id AS external
          ON external.source_id = source.source_id
         AND external.external_id =
             venue_keys.external_id
        WHERE venue.venue_id =
            external.venue_id
        """
    )

    op.alter_column(
        "venue",
        "venue_key",
        existing_type=sa.Text(),
        nullable=False,
        schema="core",
    )

    op.create_unique_constraint(
        "uq_venue_venue_key",
        "venue",
        [
            "venue_key",
        ],
        schema="core",
    )

    op.create_check_constraint(
        "ck_venue_venue_key_format",
        "venue",
        (
            "venue_key ~ "
            "'^venue_[0-9]{6}$'"
        ),
        schema="core",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_venue_venue_key_format",
        "venue",
        type_="check",
        schema="core",
    )

    op.drop_constraint(
        "uq_venue_venue_key",
        "venue",
        type_="unique",
        schema="core",
    )

    op.drop_column(
        "venue",
        "venue_key",
        schema="core",
    )