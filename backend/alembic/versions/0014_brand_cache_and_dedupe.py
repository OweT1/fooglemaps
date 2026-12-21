"""brand cache and dedupe

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-20 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from geoalchemy2 import Geography

revision: str = "0014"
down_revision: Union[str, None] = "0013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "deal_brands",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("canonical_name", sa.String(500), nullable=False),
        sa.Column("normalized_name", sa.String(500), nullable=False),
        sa.Column("aliases", postgresql.ARRAY(sa.Text()), nullable=False, server_default=sa.text("'{}'::text[]")),
        sa.Column("default_outlet_search_query", sa.Text(), nullable=True),
        sa.Column("locations_fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locations_source", sa.String(32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("normalized_name", name="uq_deal_brands_normalized_name"),
    )
    op.create_index(
        "ix_deal_brands_normalized_name_trgm",
        "deal_brands",
        ["normalized_name"],
        postgresql_using="gin",
        postgresql_ops={"normalized_name": "gin_trgm_ops"},
    )

    op.create_table(
        "deal_brand_locations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("brand_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("venue_name", sa.String(500), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("place_id", sa.String(255), nullable=True),
        sa.Column("geom", Geography(geometry_type="POINT", srid=4326), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("source", sa.String(32), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["brand_id"], ["deal_brands.id"], name="fk_deal_brand_locations_brand_id", ondelete="CASCADE"),
    )
    op.create_index("ix_deal_brand_locations_brand_id", "deal_brand_locations", ["brand_id"])
    op.create_index(
        "ix_deal_brand_locations_brand_place_id",
        "deal_brand_locations",
        ["brand_id", "place_id"],
        unique=True,
        postgresql_where=sa.text("place_id IS NOT NULL"),
    )
    op.create_index(
        "ix_deal_brand_locations_brand_address_name",
        "deal_brand_locations",
        ["brand_id", sa.text("lower(coalesce(address, ''))"), sa.text("lower(coalesce(venue_name, ''))")],
    )

    op.add_column("deals", sa.Column("brand_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_deals_brand_id", "deals", "deal_brands", ["brand_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_deals_brand_id", "deals", ["brand_id"])

    op.add_column("deal_locations", sa.Column("brand_location_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_deal_locations_brand_location_id",
        "deal_locations",
        "deal_brand_locations",
        ["brand_location_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_deal_locations_brand_location_id", "deal_locations", ["brand_location_id"])

    op.add_column("deal_posts", sa.Column("ingest_status", sa.String(32), nullable=False, server_default="ingested"))
    op.add_column("deal_posts", sa.Column("duplicate_of_deal_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("deal_posts", sa.Column("dedupe_reason", sa.Text(), nullable=True))
    op.add_column("deal_posts", sa.Column("dedupe_confidence", sa.String(16), nullable=True))
    op.create_foreign_key(
        "fk_deal_posts_duplicate_of_deal_id",
        "deal_posts",
        "deals",
        ["duplicate_of_deal_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.execute(
        sa.text(
            """
            WITH normalized AS (
                SELECT
                    d.id AS deal_id,
                    d.venue_name,
                    lower(regexp_replace(trim(d.venue_name), '\\s+', ' ', 'g')) AS normalized_name
                FROM deals d
                WHERE d.venue_name IS NOT NULL AND trim(d.venue_name) <> ''
            ),
            brand_seed AS (
                SELECT DISTINCT ON (normalized_name)
                    normalized_name,
                    venue_name AS canonical_name
                FROM normalized
                ORDER BY normalized_name, venue_name
            ),
            inserted AS (
                INSERT INTO deal_brands (canonical_name, normalized_name, locations_fetched_at, locations_source)
                SELECT
                    bs.canonical_name,
                    bs.normalized_name,
                    CASE WHEN EXISTS (
                        SELECT 1
                        FROM normalized n
                        JOIN deal_locations dl ON dl.deal_id = n.deal_id
                        WHERE n.normalized_name = bs.normalized_name
                    ) THEN now() ELSE NULL END,
                    CASE WHEN EXISTS (
                        SELECT 1
                        FROM normalized n
                        JOIN deal_locations dl ON dl.deal_id = n.deal_id
                        WHERE n.normalized_name = bs.normalized_name
                    ) THEN 'backfill' ELSE NULL END
                FROM brand_seed bs
                RETURNING id, normalized_name
            )
            UPDATE deals d
            SET brand_id = i.id
            FROM normalized n
            JOIN inserted i ON i.normalized_name = n.normalized_name
            WHERE d.id = n.deal_id
            """
        )
    )

    op.execute(
        sa.text(
            """
            INSERT INTO deal_brand_locations (brand_id, venue_name, address, place_id, geom, source, last_seen_at)
            SELECT DISTINCT ON (
                d.brand_id,
                COALESCE(dl.place_id, ''),
                lower(coalesce(dl.address, '')),
                lower(coalesce(dl.venue_name, ''))
            )
                d.brand_id,
                dl.venue_name,
                dl.address,
                dl.place_id,
                dl.geom,
                'backfill',
                now()
            FROM deal_locations dl
            JOIN deals d ON d.id = dl.deal_id
            WHERE d.brand_id IS NOT NULL
            ORDER BY
                d.brand_id,
                COALESCE(dl.place_id, ''),
                lower(coalesce(dl.address, '')),
                lower(coalesce(dl.venue_name, '')),
                dl.created_at ASC
            """
        )
    )

    op.execute(
        sa.text(
            """
            UPDATE deal_locations dl
            SET brand_location_id = dbl.id
            FROM deals d
            JOIN deal_brand_locations dbl ON dbl.brand_id = d.brand_id
            WHERE dl.deal_id = d.id
              AND d.brand_id IS NOT NULL
              AND dl.brand_location_id IS NULL
              AND (
                (dl.place_id IS NOT NULL AND dl.place_id = dbl.place_id)
                OR (
                    (dl.place_id IS NULL OR dbl.place_id IS NULL)
                    AND lower(coalesce(dl.address, '')) = lower(coalesce(dbl.address, ''))
                    AND lower(coalesce(dl.venue_name, '')) = lower(coalesce(dbl.venue_name, ''))
                )
              )
            """
        )
    )


def downgrade() -> None:
    op.drop_constraint("fk_deal_posts_duplicate_of_deal_id", "deal_posts", type_="foreignkey")
    op.drop_column("deal_posts", "dedupe_confidence")
    op.drop_column("deal_posts", "dedupe_reason")
    op.drop_column("deal_posts", "duplicate_of_deal_id")
    op.drop_column("deal_posts", "ingest_status")

    op.drop_index("ix_deal_locations_brand_location_id", table_name="deal_locations")
    op.drop_constraint("fk_deal_locations_brand_location_id", "deal_locations", type_="foreignkey")
    op.drop_column("deal_locations", "brand_location_id")

    op.drop_index("ix_deals_brand_id", table_name="deals")
    op.drop_constraint("fk_deals_brand_id", "deals", type_="foreignkey")
    op.drop_column("deals", "brand_id")

    op.drop_index("ix_deal_brand_locations_brand_address_name", table_name="deal_brand_locations")
    op.drop_index("ix_deal_brand_locations_brand_place_id", table_name="deal_brand_locations")
    op.drop_index("ix_deal_brand_locations_brand_id", table_name="deal_brand_locations")
    op.drop_table("deal_brand_locations")

    op.drop_index("ix_deal_brands_normalized_name_trgm", table_name="deal_brands")
    op.drop_table("deal_brands")
