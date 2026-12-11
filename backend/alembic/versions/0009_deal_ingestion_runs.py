"""Create deal_ingestion_runs

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-11 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: Union[str, None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "deal_ingestion_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("trigger", sa.String(32), nullable=False, server_default=sa.text("'manual'")),
        sa.Column("status", sa.String(32), nullable=False, server_default=sa.text("'running'")),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("posts_limit", sa.Integer(), nullable=True),
        sa.Column(
            "source_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("deal_sources.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("sources_total", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("sources_failed", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("new_deals", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("results", postgresql.JSONB(), nullable=True),
    )
    op.create_index(
        "ix_deal_ingestion_runs_started_at",
        "deal_ingestion_runs",
        ["started_at"],
    )
    op.create_index(
        "ix_deal_ingestion_runs_status",
        "deal_ingestion_runs",
        ["status"],
    )


def downgrade() -> None:
    op.drop_index("ix_deal_ingestion_runs_status", table_name="deal_ingestion_runs")
    op.drop_index("ix_deal_ingestion_runs_started_at", table_name="deal_ingestion_runs")
    op.drop_table("deal_ingestion_runs")
