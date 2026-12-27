from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from commons import settings
from commons.logger import logger
from telepromos.models import Deal, DealIngestionRun, DealSource
from telepromos.notifier import notify_new_deals
from telepromos.schemas import (
    IngestionResponse,
    IngestionResult,
    IngestionStatus,
    RetryIngestionStatus,
)

from .deals_ingestor import ingest_source_posts, sync_deal_sources_from_config


def _error_message(exc: Exception) -> str:
    return str(exc) or exc.__class__.__name__


async def enqueue_ingestion_run(
    session: AsyncSession,
    *,
    trigger: str,
    posts_limit: int | None = None,
    source_id: UUID | None = None,
    notify: bool = True,
) -> DealIngestionRun:
    """Queue a PENDING ingestion run for the poller to pick up.

    If an identical run (same trigger + source) is already pending, the
    existing run is returned instead of queuing a duplicate.
    """
    existing_query = select(DealIngestionRun).where(
        DealIngestionRun.status == IngestionStatus.PENDING,
        DealIngestionRun.trigger == trigger,
    )
    if source_id is None:
        existing_query = existing_query.where(DealIngestionRun.source_id.is_(None))
    else:
        existing_query = existing_query.where(DealIngestionRun.source_id == source_id)

    existing = (
        await session.execute(existing_query.order_by(DealIngestionRun.created_at).limit(1))
    ).scalar_one_or_none()
    if existing is not None:
        logger.info(
            "Ingestion run already pending (trigger={} source={}), reusing {}",
            trigger,
            source_id,
            existing.id,
        )
        return existing

    run = DealIngestionRun(
        trigger=trigger,
        status=IngestionStatus.PENDING,
        posts_limit=posts_limit,
        source_id=source_id,
        notify=notify,
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)
    logger.info("Queued ingestion run {} (trigger={} source={})", run.id, trigger, source_id)
    return run


async def claim_next_pending_run(session: AsyncSession) -> UUID | None:
    """Atomically claim the oldest pending run and mark it RUNNING.

    Uses ``FOR UPDATE SKIP LOCKED`` so concurrent pollers never claim the same
    run. The caller must be inside a transaction; the commit here releases the
    row lock while leaving the run marked RUNNING.
    """
    stmt = (
        select(DealIngestionRun)
        .where(DealIngestionRun.status == IngestionStatus.PENDING)
        .order_by(DealIngestionRun.created_at.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    run = (await session.execute(stmt)).scalar_one_or_none()
    if run is None:
        return None

    run.status = IngestionStatus.RUNNING
    run.started_at = datetime.now(timezone.utc)
    run.attempts = (run.attempts or 0) + 1
    await session.commit()
    return run.id


async def mark_stuck_runs(session: AsyncSession, stuck_after_seconds: int) -> int:
    """Flag runs that have been RUNNING for too long as STUCK."""
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=stuck_after_seconds)
    now = datetime.now(timezone.utc)
    stmt = (
        update(DealIngestionRun)
        .where(
            DealIngestionRun.status == IngestionStatus.RUNNING,
            DealIngestionRun.started_at.is_not(None),
            DealIngestionRun.started_at < cutoff,
        )
        .values(
            status=IngestionStatus.STUCK,
            finished_at=now,
            error=f"Run exceeded {stuck_after_seconds}s without finishing; marked stuck",
        )
        .execution_options(synchronize_session=False)
    )
    result = await session.execute(stmt)
    await session.commit()
    return result.rowcount or 0


async def retry_ingestion_run(session: AsyncSession, run_id: UUID) -> DealIngestionRun:
    """Reset a FAILED/STUCK run back to PENDING so the poller re-processes it."""
    run = await session.get(DealIngestionRun, run_id)
    if run is None:
        raise LookupError("Run not found")
    try:
        RetryIngestionStatus(run.status)
    except ValueError as exc:
        raise ValueError(f"Run status '{run.status}' cannot be retried") from exc

    run.status = IngestionStatus.PENDING
    run.started_at = None
    run.finished_at = None
    run.error = None
    run.results = None
    run.sources_total = 0
    run.sources_failed = 0
    run.new_deals = 0
    await session.commit()
    await session.refresh(run)
    logger.info("Re-queued ingestion run {} for retry", run_id)
    return run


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
        status = IngestionStatus.FAILED
    elif failed == 0:
        status = IngestionStatus.SUCCESSFUL
    elif failed == len(results):
        status = IngestionStatus.FAILED
    else:
        # Some (but not all) sources failed; kept retryable.
        status = IngestionStatus.PARTIAL

    run.status = status
    run.finished_at = datetime.now(timezone.utc)
    run.sources_total = len(results)
    run.sources_failed = failed
    run.new_deals = new_deals
    run.error = error
    run.results = results
    await session.commit()


async def process_ingestion_run(
    session: AsyncSession, run_id: UUID
) -> IngestionResponse:
    """Execute a claimed (RUNNING) run and record its outcome."""
    run = await session.get(DealIngestionRun, run_id)
    if run is None:
        raise ValueError("Run not found")

    posts_limit = run.posts_limit or settings.posts_per_creator
    source_id = run.source_id
    notify = run.notify

    results: list[IngestionResult] = []
    new_deals: list[Deal] = []

    try:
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

        for deal_source in sources:
            source_id_str = str(deal_source.id)
            source_username = deal_source.username
            source_media = deal_source.media_source
            if source_media != "instagram":
                results.append(
                    IngestionResult(
                        source_id=source_id_str,
                        username=source_username,
                        media_source=source_media,
                        new_deals=0,
                        error=f"Unsupported media source: {source_media}",
                    )
                )
                continue

            try:
                source_deals = await ingest_source_posts(
                    deal_source, session, posts_limit=posts_limit
                )
            except Exception as exc:
                logger.exception("Deal ingestion failed for source {}", source_username)
                try:
                    await session.rollback()
                except Exception:
                    logger.warning("Rollback failed after source error; session may be invalid")
                    raise
                results.append(
                    IngestionResult(
                        source_id=source_id_str,
                        username=source_username,
                        media_source=source_media,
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

    except Exception as exc:
        logger.exception("Deal ingestion run {} failed", run_id)
        try:
            await session.rollback()
        except Exception:
            logger.warning("Rollback failed after run error; recording failure in fresh session")
        try:
            await finish_ingestion_run(
                session,
                run_id,
                results=[result.model_dump() for result in results],
                new_deals=len(new_deals),
                error=_error_message(exc),
            )
        except Exception:
            logger.warning("Failed to record run failure on current session, retrying with fresh session")
            from commons.db import get_session_factory

            factory = await get_session_factory()
            async with factory() as err_session:
                await finish_ingestion_run(
                    err_session,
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
