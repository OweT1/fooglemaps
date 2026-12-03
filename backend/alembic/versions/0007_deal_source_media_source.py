"""Add media_source to deal_sources

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-01 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007"
down_revision: Union[str, None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "deal_sources",
        sa.Column(
            "media_source",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'instagram'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("deal_sources", "media_source")
