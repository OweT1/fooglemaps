from datetime import datetime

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


class IngestionRunRow(BaseModel):
    id: str
    trigger: str
    status: str
    started_at: datetime
    finished_at: datetime | None = None
    posts_limit: int | None = None
    sources_total: int = 0
    sources_failed: int = 0
    new_deals: int = 0
    error: str | None = None
    results: list[IngestionResult] = Field(default_factory=list)
