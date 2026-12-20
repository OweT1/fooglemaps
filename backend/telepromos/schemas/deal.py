from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class DealSourceCredit(BaseModel):
    username: str
    media_source: Literal["instagram", "telegram"] = "instagram"


class DealSourceRow(BaseModel):
    id: str
    username: str
    media_source: str = "instagram"
    is_active: bool
    last_checked_at: Optional[datetime] = None
    created_at: Optional[datetime] = None


class DealPostRow(BaseModel):
    id: str
    source_id: str
    shortcode: str
    caption: Optional[str] = None
    taken_at: Optional[datetime] = None
    location_name: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    ingest_status: str = "ingested"
    duplicate_of_deal_id: Optional[str] = None
    dedupe_reason: Optional[str] = None
    dedupe_confidence: Optional[str] = None
    created_at: Optional[datetime] = None


class DealRow(BaseModel):
    id: str
    title: str
    venue_name: str
    category: str = "others"
    address: Optional[str] = None
    discount_text: Optional[str] = None
    pct_off: Optional[int] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    source_post_id: Optional[str] = None
    created_at: datetime


class DealLocationRow(BaseModel):
    id: str
    venue_name: Optional[str] = None
    address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None


class DealDetail(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    venue_name: str
    category: str = "others"
    address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    locations: list[DealLocationRow] = Field(default_factory=list)
    discount_text: Optional[str] = None
    pct_off: Optional[int] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    terms: Optional[str] = None
    source_post_id: Optional[str] = None
    source_post_url: Optional[str] = None
    created_at: datetime


class DealListRow(BaseModel):
    id: str
    title: str
    venue_name: str
    category: str = "others"
    address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    discount_text: Optional[str] = None
    pct_off: Optional[int] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    source_post_id: Optional[str] = None


class DealLocationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Optional[str] = None
    brand_location_id: Optional[str] = None
    venue_name: Optional[str] = None
    address: Optional[str] = None
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lng: Optional[float] = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def validate_paired_fields(self) -> "DealLocationUpdate":
        data = self.model_dump(exclude_unset=True)
        if ("lat" in data) != ("lng" in data):
            raise ValueError("lat and lng must be provided together for each location")
        return self


class DealUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Optional[str] = Field(default=None, min_length=1, max_length=500)
    description: Optional[str] = None
    venue_name: Optional[str] = Field(default=None, min_length=1, max_length=500)
    category: Optional[Literal["food", "skincare", "others", "new_openings"]] = None
    address: Optional[str] = None
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lng: Optional[float] = Field(default=None, ge=-180, le=180)
    locations: Optional[list[DealLocationUpdate]] = None
    selected_brand_location_ids: Optional[list[str]] = None
    discount_text: Optional[str] = None
    pct_off: Optional[int] = Field(default=None, ge=0, le=100)
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    terms: Optional[str] = None

    @field_validator("valid_from", "valid_until")
    @classmethod
    def normalize_datetime(cls, value: Optional[datetime]) -> Optional[datetime]:
        if value is None:
            return value
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_paired_fields(self) -> "DealUpdate":
        data = self.model_dump(exclude_unset=True)
        if ("lat" in data) != ("lng" in data):
            raise ValueError("lat and lng must be provided together")
        valid_from = data.get("valid_from")
        valid_until = data.get("valid_until")
        if valid_from and valid_until and valid_from > valid_until:
            raise ValueError("valid_from must be before valid_until")
        return self
