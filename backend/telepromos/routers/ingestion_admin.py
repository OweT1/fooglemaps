from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commons.db import get_db_session
from telepromos.models import DealIngestionRun
from telepromos.schemas import IngestionRequest, IngestionResponse, IngestionRunRow
from telepromos.services import run_deal_ingestion
from telepromos.telegram_auth import get_current_admin_user

router = APIRouter(prefix="/api/admin/ingestion", tags=["admin-ingestion"])


def _serialize_run(run: DealIngestionRun) -> IngestionRunRow:
    return IngestionRunRow(
        id=str(run.id),
        trigger=run.trigger,
        status=run.status,
        started_at=run.started_at,
        finished_at=run.finished_at,
        posts_limit=run.posts_limit,
        sources_total=run.sources_total,
        sources_failed=run.sources_failed,
        new_deals=run.new_deals,
        error=run.error,
        results=run.results or [],
    )


@router.get(
    "/runs",
    response_model=list[IngestionRunRow],
    dependencies=[Depends(get_current_admin_user)],
)
async def list_ingestion_runs(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db_session),
):
    result = await session.execute(
        select(DealIngestionRun)
        .order_by(DealIngestionRun.started_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [_serialize_run(run) for run in result.scalars().all()]


@router.post(
    "/run",
    response_model=IngestionResponse,
    dependencies=[Depends(get_current_admin_user)],
)
async def trigger_ingestion(
    payload: IngestionRequest,
    session: AsyncSession = Depends(get_db_session),
):
    source_id = None
    if payload.source_id:
        try:
            source_id = UUID(payload.source_id)
        except ValueError:
            raise HTTPException(status_code=404, detail="Source not found")

    try:
        return await run_deal_ingestion(
            session,
            trigger="manual",
            posts_limit=payload.posts_limit,
            source_id=source_id,
            notify=payload.notify,
        )
    except ValueError:
        raise HTTPException(status_code=404, detail="Source not found")
