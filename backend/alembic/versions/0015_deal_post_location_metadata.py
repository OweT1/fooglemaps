"""Persist post location metadata

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-20 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0015"
down_revision: Union[str, None] = "0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("deal_posts", sa.Column("location_name", sa.String(500), nullable=True))
    op.add_column("deal_posts", sa.Column("lat", sa.Float(), nullable=True))
    op.add_column("deal_posts", sa.Column("lng", sa.Float(), nullable=True))

    op.execute(
        sa.text(
            r"""
            UPDATE deal_posts p
            SET
                location_name = COALESCE(
                    p.location_name,
                    NULLIF(p.raw_json -> 'location' ->> 'name', '')
                ),
                lat = COALESCE(
                    p.lat,
                    CASE
                        WHEN NULLIF(btrim(p.raw_json ->> 'lat'), '') ~ '^[-+]?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?$'
                        THEN btrim(p.raw_json ->> 'lat')::double precision
                    END,
                    CASE
                        WHEN jsonb_typeof(p.raw_json -> 'location') = 'object'
                             AND NULLIF(btrim(p.raw_json -> 'location' ->> 'lat'), '') ~ '^[-+]?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?$'
                        THEN btrim(p.raw_json -> 'location' ->> 'lat')::double precision
                    END
                ),
                lng = COALESCE(
                    p.lng,
                    CASE
                        WHEN NULLIF(btrim(p.raw_json ->> 'lng'), '') ~ '^[-+]?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?$'
                        THEN btrim(p.raw_json ->> 'lng')::double precision
                    END,
                    CASE
                        WHEN jsonb_typeof(p.raw_json -> 'location') = 'object'
                             AND NULLIF(btrim(p.raw_json -> 'location' ->> 'lng'), '') ~ '^[-+]?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?$'
                        THEN btrim(p.raw_json -> 'location' ->> 'lng')::double precision
                    END
                )
            WHERE p.raw_json IS NOT NULL
            """
        )
    )


def downgrade() -> None:
    op.drop_column("deal_posts", "lng")
    op.drop_column("deal_posts", "lat")
    op.drop_column("deal_posts", "location_name")
