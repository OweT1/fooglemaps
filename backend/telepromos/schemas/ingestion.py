from pydantic import BaseModel, Field

from commons import settings


class IngestionRequest(BaseModel):
    source_id: str | None = None
    posts_limit: int = Field(default=settings.posts_per_creator, ge=1, le=50)
    notify: bool = True


class IngestionResult(BaseModel):
    source_id: str
    username: str
    media_source: str
    new_deals: int
    error: str | None = None


class IngestionResponse(BaseModel):
    ingested: dict[str, int]
    sources: list[IngestionResult]
    total_new_deals: int
    notified: bool
