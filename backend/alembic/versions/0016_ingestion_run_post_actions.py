"""Add post action fields to ingestion runs

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-27 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0016"
down_revision: Union[str, None] = "0015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "deal_ingestion_runs",
        sa.Column("action", sa.String(32), nullable=False, server_default="source_ingest"),
    )
    op.add_column(
        "deal_ingestion_runs",
        sa.Column("deal_post_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_deal_ingestion_runs_deal_post_id",
        "deal_ingestion_runs",
        "deal_posts",
        ["deal_post_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_deal_ingestion_runs_deal_post_id", "deal_ingestion_runs", ["deal_post_id"])


def downgrade() -> None:
    op.drop_index("ix_deal_ingestion_runs_deal_post_id", table_name="deal_ingestion_runs")
    op.drop_constraint("fk_deal_ingestion_runs_deal_post_id", "deal_ingestion_runs", type_="foreignkey")
    op.drop_column("deal_ingestion_runs", "deal_post_id")
    op.drop_column("deal_ingestion_runs", "action")
