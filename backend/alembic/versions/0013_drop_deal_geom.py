"""Drop legacy geom from deals (moved to deal_locations)

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-16 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from geoalchemy2 import Geography

revision: str = "0013"
down_revision: Union[str, None] = "0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Backfill any legacy geom/address not yet copied (safety for rows created before 0012 ran).
    op.execute(
        sa.text(
            """
            INSERT INTO deal_locations (deal_id, venue_name, address, geom)
            SELECT d.id, d.venue_name, d.address, d.geom
            FROM deals d
            WHERE (d.geom IS NOT NULL OR d.address IS NOT NULL OR d.venue_name IS NOT NULL)
              AND NOT EXISTS (
                SELECT 1 FROM deal_locations dl WHERE dl.deal_id = d.id
              )
            """
        )
    )
    # Also backfill missing address on existing location rows from deals.address.
    op.execute(
        sa.text(
            """
            UPDATE deal_locations dl
            SET address = d.address
            FROM deals d
            WHERE dl.deal_id = d.id
              AND dl.address IS NULL
              AND d.address IS NOT NULL
            """
        )
    )
    op.drop_column("deals", "geom")
    op.drop_column("deals", "address")


def downgrade() -> None:
    op.add_column(
        "deals",
        sa.Column("geom", Geography(geometry_type="POINT", srid=4326), nullable=True),
    )
    op.add_column(
        "deals",
        sa.Column("address", sa.Text(), nullable=True),
    )
    op.execute(
        sa.text(
            """
            UPDATE deals d
            SET geom = dl.geom,
                address = COALESCE(d.address, dl.address)
            FROM (
                SELECT DISTINCT ON (deal_id) deal_id, geom, address
                FROM deal_locations
                ORDER BY deal_id, created_at ASC
            ) dl
            WHERE dl.deal_id = d.id
            """
        )
    )
