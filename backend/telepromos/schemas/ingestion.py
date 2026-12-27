from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from commons import settings


class IngestionAction(StrEnum):
    SOURCE_INGEST = "source_ingest"
    RESCRAPE = "rescrape"
    REEXTRACT = "reextract"
    REINGEST = "reingest"


class RetryIngestionStatus(StrEnum):
    """Terminal run statuses that may be re-queued for another attempt."""

    PARTIAL = "partial"
    FAILED = "failed"
    STUCK = "stuck"


class IngestionStatus(StrEnum):
    """Lifecycle status of a deal ingestion run.

    The retryable members reuse :class:`RetryIngestionStatus` values so the two
    enums stay in sync. Members are strings and can be used directly against
    the DB ``status`` column.
    """

    PARTIAL = RetryIngestionStatus.PARTIAL.value
    FAILED = RetryIngestionStatus.FAILED.value
    STUCK = RetryIngestionStatus.STUCK.value
    PENDING = "pending"
    RUNNING = "running"
    SUCCESSFUL = "successful"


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
    details: dict | None = None


class IngestionResponse(BaseModel):
    ingested: dict[str, int]
    sources: list[IngestionResult]
    total_new_deals: int
    notified: bool


class IngestionRunRow(BaseModel):
    id: str
    trigger: str
    action: str = IngestionAction.SOURCE_INGEST.value
    deal_post_id: str | None = None
    status: str
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    posts_limit: int | None = None
    notify: bool = True
    attempts: int = 0
    sources_total: int = 0
    sources_failed: int = 0
    new_deals: int = 0
    error: str | None = None
    results: list[IngestionResult] = Field(default_factory=list)

    @classmethod
    def from_run(cls, run) -> "IngestionRunRow":
        return cls(
            id=str(run.id),
            trigger=run.trigger,
            action=run.action,
            deal_post_id=str(run.deal_post_id) if run.deal_post_id else None,
            status=run.status,
            created_at=run.created_at,
            started_at=run.started_at,
            finished_at=run.finished_at,
            posts_limit=run.posts_limit,
            notify=run.notify,
            attempts=run.attempts,
            sources_total=run.sources_total,
            sources_failed=run.sources_failed,
            new_deals=run.new_deals,
            error=run.error,
            results=run.results or [],
        )
