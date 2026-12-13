from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from commons import settings
from commons.db import get_db_session
from commons.logger import logger
from telepromos.services import enqueue_ingestion_run

router = APIRouter(tags=["refresh"])


@router.post("")
async def refresh(session: AsyncSession = Depends(get_db_session)):
    logger.info("Manual TelePromos refresh triggered")
    run = await enqueue_ingestion_run(
        session,
        trigger="refresh",
        posts_limit=settings.posts_per_creator,
        notify=True,
    )
    logger.info("Manual TelePromos refresh queued as run {}", run.id)
    return {"queued": True, "run_id": str(run.id), "status": run.status}
