from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class AdminOverview(BaseModel):
    now_utc: datetime
    counts: dict[str, int]


class AdminDealRow(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    venue_name: str
    category: str = "others"
    address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    discount_text: Optional[str] = None
    pct_off: Optional[int] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    terms: Optional[str] = None
    source_post_id: Optional[str] = None
    source_post_url: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class AdminDealDetail(AdminDealRow):
    pass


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
