import asyncio
from datetime import datetime, timezone

from sqlalchemy import func, select

from commons import settings
from commons.db import get_session_factory
from commons.logger import logger
from telepromos.models import DealIngestionRun
from telepromos.schemas import IngestionStatus
from telepromos.services.ingestion_runs import (
    claim_next_pending_run,
    mark_stuck_runs,
    process_ingestion_run,
)

# The worker processes exactly one run at a time. A Postgres advisory lock
# makes that a global guarantee even when several machines run the poller.
MAX_CONCURRENT_RUNS = 1
_INGESTION_ADVISORY_LOCK_KEY = 0x0D3411A7

_health: dict = {
    "running": 0,
    "pending": 0,
    "max_concurrent": MAX_CONCURRENT_RUNS,
    "stuck_marked": 0,
    "checked_at": None,
}


def get_ingestion_health() -> dict:
    """Latest snapshot of the poller, safe to expose from a health endpoint."""
    return dict(_health)


async def _count_status(session, status: str) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(DealIngestionRun)
        .where(DealIngestionRun.status == status)
    )
    return count or 0


async def _process_one_pending_run() -> None:
    """Claim and run a single PENDING job, holding a global advisory lock."""
    factory = await get_session_factory()
    async with factory() as session:
        got_lock = await session.scalar(
            select(func.pg_try_advisory_lock(_INGESTION_ADVISORY_LOCK_KEY))
        )
        if not got_lock:
            logger.info(
                "Ingestion worker: another worker holds the lock, skipping this cycle"
            )
            return

        run_id = None
        try:
            run_id = await claim_next_pending_run(session)
            if run_id is None:
                return

            _health["running"] = 1
            logger.info(
                "Ingestion worker: claimed run {} ({}/{} running)",
                run_id,
                MAX_CONCURRENT_RUNS,
                MAX_CONCURRENT_RUNS,
            )
            try:
                await process_ingestion_run(session, run_id)
                logger.info("Ingestion worker: run {} finished", run_id)
            except Exception:
                logger.exception("Ingestion worker: run {} failed", run_id)
        finally:
            # Unlock on a fresh session if the worker session was poisoned by a
            # dropped DB connection during processing.
            try:
                await session.rollback()
                await session.scalar(
                    select(func.pg_advisory_unlock(_INGESTION_ADVISORY_LOCK_KEY))
                )
            except Exception:
                logger.warning(
                    "Ingestion worker: unlock on worker session failed, using fresh session"
                )
                try:
                    async with factory() as unlock_session:
                        await unlock_session.scalar(
                            select(func.pg_advisory_unlock(_INGESTION_ADVISORY_LOCK_KEY))
                        )
                except Exception:
                    logger.exception("Ingestion worker: failed to release advisory lock")


async def ingestion_poller_loop() -> None:
    """Every cycle: flag stuck runs, then process at most one pending run."""
    interval = settings.ingestion_poll_interval_seconds
    stuck_after = settings.ingestion_stuck_after_seconds
    logger.info(
        "Ingestion poller started (interval={}s, stuck_after={}s, max_concurrent={})",
        interval,
        stuck_after,
        MAX_CONCURRENT_RUNS,
    )

    factory = await get_session_factory()
    while True:
        try:
            # 1) Start of each health check: flag any run stuck too long.
            async with factory() as session:
                stuck_marked = await mark_stuck_runs(session, stuck_after)
            if stuck_marked:
                logger.warning(
                    "Ingestion worker: marked {} stuck run(s) as STUCK", stuck_marked
                )

            # 2) Process at most one pending run this cycle.
            await _process_one_pending_run()

            # 3) Report the resulting health snapshot (running is 0 or 1).
            async with factory() as session:
                running = await _count_status(session, IngestionStatus.RUNNING)
                pending = await _count_status(session, IngestionStatus.PENDING)

            _health.update(
                running=running,
                pending=pending,
                max_concurrent=MAX_CONCURRENT_RUNS,
                stuck_marked=stuck_marked,
                checked_at=datetime.now(timezone.utc).isoformat(),
            )
            logger.info(
                "Ingestion health: {}/{} running · {} pending · {} newly stuck",
                running,
                MAX_CONCURRENT_RUNS,
                pending,
                stuck_marked,
            )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("Ingestion poller error: {}", e)

        await asyncio.sleep(interval)
