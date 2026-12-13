"""Ingestion job queue fields

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-13 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0010"
down_revision: Union[str, None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "deal_ingestion_runs",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.add_column(
        "deal_ingestion_runs",
        sa.Column(
            "notify",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )
    op.add_column(
        "deal_ingestion_runs",
        sa.Column(
            "attempts",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )
    op.alter_column(
        "deal_ingestion_runs",
        "started_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=True,
        server_default=None,
    )
    op.alter_column(
        "deal_ingestion_runs",
        "status",
        existing_type=sa.String(32),
        server_default=sa.text("'pending'"),
    )

    # Backfill enqueue time for existing runs, and move the old "success"
    # status onto the new name. "partial"/"failed"/"running" are unchanged.
    op.execute(
        "UPDATE deal_ingestion_runs SET created_at = started_at "
        "WHERE started_at IS NOT NULL"
    )
    op.execute(
        "UPDATE deal_ingestion_runs SET status = 'successful' WHERE status = 'success'"
    )

    op.create_index(
        "ix_deal_ingestion_runs_status_created_at",
        "deal_ingestion_runs",
        ["status", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_deal_ingestion_runs_status_created_at",
        table_name="deal_ingestion_runs",
    )

    # States that did not exist in the previous schema collapse back.
    op.execute(
        "UPDATE deal_ingestion_runs SET status = 'success' WHERE status = 'successful'"
    )
    op.execute(
        "UPDATE deal_ingestion_runs SET status = 'failed' WHERE status = 'stuck'"
    )
    op.execute(
        "UPDATE deal_ingestion_runs SET status = 'failed' WHERE status = 'pending'"
    )

    # pending/running rows have no started_at; backfill from created_at before
    # restoring the NOT NULL constraint.
    op.execute(
        "UPDATE deal_ingestion_runs SET started_at = created_at "
        "WHERE started_at IS NULL"
    )
    op.alter_column(
        "deal_ingestion_runs",
        "status",
        existing_type=sa.String(32),
        server_default=sa.text("'running'"),
    )
    op.alter_column(
        "deal_ingestion_runs",
        "started_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    )

    op.drop_column("deal_ingestion_runs", "attempts")
    op.drop_column("deal_ingestion_runs", "notify")
    op.drop_column("deal_ingestion_runs", "created_at")
