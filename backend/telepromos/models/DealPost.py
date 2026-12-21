import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Float, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from commons.db import Base


class DealPost(Base):
    __tablename__ = "deal_posts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("deal_sources.id", ondelete="CASCADE"), nullable=False
    )
    shortcode: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False, index=True
    )
    caption: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    raw_json: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    taken_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    location_name: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lng: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ingest_status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="ingested", default="ingested"
    )
    duplicate_of_deal_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("deals.id", ondelete="SET NULL"), nullable=True
    )
    dedupe_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    dedupe_confidence: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    source: Mapped["DealSource"] = relationship(back_populates="posts")
    deals: Mapped[list["Deal"]] = relationship(
        back_populates="source_post",
        foreign_keys="Deal.source_post_id",
        primaryjoin="DealPost.id==Deal.source_post_id",
    )
    duplicate_of_deal: Mapped[Optional["Deal"]] = relationship(
        foreign_keys=[duplicate_of_deal_id],
        primaryjoin="DealPost.duplicate_of_deal_id==Deal.id",
    )