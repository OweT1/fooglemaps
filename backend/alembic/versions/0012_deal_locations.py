"""Create deal_locations and backfill from deals

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-16 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from geoalchemy2 import Geography

revision: str = "0012"
down_revision: Union[str, None] = "0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "deal_locations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("deal_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("venue_name", sa.String(500), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("place_id", sa.String(255), nullable=True),
        sa.Column("geom", Geography(geometry_type="POINT", srid=4326), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["deal_id"], ["deals.id"], name="fk_deal_locations_deal_id", ondelete="CASCADE"
        ),
    )
    op.create_index("ix_deal_locations_deal_id", "deal_locations", ["deal_id"])
    op.create_index("ix_deal_locations_geom", "deal_locations", ["geom"], postgresql_using="gist")

    # Backfill one location per existing deal that has location data.
    op.execute(
        sa.text(
            """
            INSERT INTO deal_locations (deal_id, venue_name, address, geom)
            SELECT id, venue_name, address, geom
            FROM deals
            WHERE geom IS NOT NULL OR address IS NOT NULL OR venue_name IS NOT NULL
            """
        )
    )


def downgrade() -> None:
    op.drop_index("ix_deal_locations_geom", table_name="deal_locations")
    op.drop_index("ix_deal_locations_deal_id", table_name="deal_locations")
    op.drop_table("deal_locations")
