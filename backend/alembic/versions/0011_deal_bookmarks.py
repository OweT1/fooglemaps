"""Create deal_bookmarks join table

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-13 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: Union[str, None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "deal_bookmarks",
        sa.Column("telegram_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("deal_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["telegram_user_id"],
            ["telegram_users.id"],
            name="fk_deal_bookmarks_telegram_user_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["deal_id"],
            ["deals.id"],
            name="fk_deal_bookmarks_deal_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("telegram_user_id", "deal_id"),
    )
    op.create_index("ix_deal_bookmarks_deal_id", "deal_bookmarks", ["deal_id"])


def downgrade() -> None:
    op.drop_index("ix_deal_bookmarks_deal_id", table_name="deal_bookmarks")
    op.drop_table("deal_bookmarks")
