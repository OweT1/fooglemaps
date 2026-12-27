import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from commons.db import Base


class DealIngestionRun(Base):
    __tablename__ = "deal_ingestion_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    trigger: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="manual"
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="pending", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    posts_limit: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    source_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("deal_sources.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="source_ingest"
    )
    deal_post_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("deal_posts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    notify: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true"
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    sources_total: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    sources_failed: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    new_deals: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    results: Mapped[Optional[list[dict]]] = mapped_column(JSONB, nullable=True)
