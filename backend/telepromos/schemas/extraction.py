from datetime import datetime

from pydantic import BaseModel, Field


class ExtractedLocation(BaseModel):
    venue_name: str | None = None
    address: str | None = None


class ExtractedDeal(BaseModel):
    title: str | None = None
    brand_name: str | None = None
    venue_name: str | None = None
    category: str | None = None
    address: str | None = None
    locations: list[ExtractedLocation] = Field(default_factory=list)
    excluded_locations: list[ExtractedLocation] = Field(default_factory=list)
    applies_to_all_outlets: bool = False
    outlet_search_query: str | None = None
    is_online_platform: bool = False
    has_physical_locations: bool = True
    discount_text: str | None = None
    pct_off: int | None = None
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    terms: str | None = None
    description: str | None = None
