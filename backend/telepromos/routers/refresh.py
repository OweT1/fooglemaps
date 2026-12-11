from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from commons import settings
from commons.db import get_db_session
from commons.logger import logger
from telepromos.services import run_deal_ingestion

router = APIRouter(tags=["refresh"])


@router.post("")
async def refresh(session: AsyncSession = Depends(get_db_session)):
    logger.info("Manual TelePromos refresh triggered")
    result = await run_deal_ingestion(
        session,
        trigger="refresh",
        posts_limit=settings.posts_per_creator,
        notify=True,
    )
    logger.info("Manual TelePromos refresh complete: {}", result.ingested)
    return {"ingested": result.ingested}
