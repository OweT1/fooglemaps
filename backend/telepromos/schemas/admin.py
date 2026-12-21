from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class AdminOverview(BaseModel):
    now_utc: datetime
    counts: dict[str, int]


class AdminDealLocationRow(BaseModel):
    id: str
    brand_location_id: Optional[str] = None
    venue_name: Optional[str] = None
    address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    place_id: Optional[str] = None


class AdminDealRow(BaseModel):
    id: str
    brand_id: Optional[str] = None
    brand_name: Optional[str] = None
    title: str
    description: Optional[str] = None
    venue_name: str
    category: str = "others"
    address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    locations: list[AdminDealLocationRow] = Field(default_factory=list)
    location_count: int = 0
    discount_text: Optional[str] = None
    pct_off: Optional[int] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    terms: Optional[str] = None
    source_post_id: Optional[str] = None
    source_post_shortcode: Optional[str] = None
    source_post_url: Optional[str] = None
    source_post_ingest_status: Optional[str] = None
    source_post_caption: Optional[str] = None
    source_post_location_name: Optional[str] = None
    source_post_lat: Optional[float] = None
    source_post_lng: Optional[float] = None
    created_at: datetime
    updated_at: datetime


class AdminDealDetail(AdminDealRow):
    pass


class AdminBrandLocationRow(BaseModel):
    id: str
    venue_name: Optional[str] = None
    address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    place_id: Optional[str] = None
    is_active: bool = True
    included: bool = False
    deal_location_id: Optional[str] = None


class AdminSourceRow(BaseModel):
    id: str
    username: str
    media_source: str
    is_active: bool
    last_checked_at: datetime | None = None


class TelegramUserRow(BaseModel):
    id: str
    telegram_id: int
    chat_id: Optional[int] = None
    username: Optional[str] = None
    first_name: Optional[str] = None
    notify_enabled: bool
    created_at: Optional[datetime] = None
