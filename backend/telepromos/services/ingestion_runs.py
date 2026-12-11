from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commons.logger import logger
from telepromos.models import Deal, DealIngestionRun, DealSource
from telepromos.notifier import notify_new_deals
from telepromos.schemas import IngestionResponse, IngestionResult

from .deals_ingestor import ingest_source_posts, sync_deal_sources_from_config


def _error_message(exc: Exception) -> str:
    return str(exc) or exc.__class__.__name__


async def start_ingestion_run(
    session: AsyncSession,
    *,
    trigger: str,
    posts_limit: int | None = None,
    source_id: UUID | None = None,
) -> UUID:
    run = DealIngestionRun(
        trigger=trigger,
        status="running",
        posts_limit=posts_limit,
        source_id=source_id,
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)
    return run.id


async def finish_ingestion_run(
    session: AsyncSession,
    run_id: UUID,
    *,
    results: list[dict] | None = None,
    new_deals: int = 0,
    error: str | None = None,
) -> None:
    run = await session.get(DealIngestionRun, run_id)
    if run is None:
        return

    results = results or []
    failed = sum(1 for result in results if result.get("error"))
    if error:
        status = "failed"
    elif failed == 0:
        status = "success"
    elif failed == len(results):
        status = "failed"
    else:
        status = "partial"

    run.status = status
    run.finished_at = datetime.now(timezone.utc)
    run.sources_total = len(results)
    run.sources_failed = failed
    run.new_deals = new_deals
    run.error = error
    run.results = results
    await session.commit()


async def run_deal_ingestion(
    session: AsyncSession,
    *,
    trigger: str,
    posts_limit: int,
    source_id: UUID | None = None,
    notify: bool = True,
) -> IngestionResponse:
    await sync_deal_sources_from_config(session)

    if source_id is not None:
        source = await session.get(DealSource, source_id)
        if source is None:
            raise ValueError("Source not found")
        sources = [source]
    else:
        result = await session.execute(
            select(DealSource)
            .where(DealSource.is_active == True)  # noqa: E712
            .order_by(DealSource.username.asc())
        )
        sources = list(result.scalars().all())

    run_id = await start_ingestion_run(
        session,
        trigger=trigger,
        posts_limit=posts_limit,
        source_id=source_id,
    )

    results: list[IngestionResult] = []
    new_deals: list[Deal] = []

    try:
        for deal_source in sources:
            if deal_source.media_source != "instagram":
                results.append(
                    IngestionResult(
                        source_id=str(deal_source.id),
                        username=deal_source.username,
                        media_source=deal_source.media_source,
                        new_deals=0,
                        error=f"Unsupported media source: {deal_source.media_source}",
                    )
                )
                continue

            try:
                async with session.begin_nested():
                    source_deals = await ingest_source_posts(
                        deal_source, session, posts_limit=posts_limit
                    )
            except Exception as exc:
                logger.exception(
                    "Deal ingestion failed for source {}", deal_source.username
                )
                results.append(
                    IngestionResult(
                        source_id=str(deal_source.id),
                        username=deal_source.username,
                        media_source=deal_source.media_source,
                        new_deals=0,
                        error=_error_message(exc),
                    )
                )
                continue

            new_deals.extend(source_deals)
            results.append(
                IngestionResult(
                    source_id=str(deal_source.id),
                    username=deal_source.username,
                    media_source=deal_source.media_source,
                    new_deals=len(source_deals),
                )
            )

        await session.commit()
    except Exception as exc:
        logger.exception("Deal ingestion run failed")
        await session.rollback()
        await finish_ingestion_run(
            session,
            run_id,
            results=[result.model_dump() for result in results],
            new_deals=len(new_deals),
            error=_error_message(exc),
        )
        raise

    if notify and new_deals:
        try:
            await notify_new_deals(session, new_deals)
        except Exception:
            logger.exception("Failed to notify users about new deals")

    await finish_ingestion_run(
        session,
        run_id,
        results=[result.model_dump() for result in results],
        new_deals=len(new_deals),
        error=None,
    )

    return IngestionResponse(
        ingested={result.username: result.new_deals for result in results},
        sources=results,
        total_new_deals=len(new_deals),
        notified=bool(new_deals and notify),
    )
