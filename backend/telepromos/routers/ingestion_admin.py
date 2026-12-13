from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commons.db import get_db_session
from telepromos.models import DealIngestionRun, DealSource
from telepromos.schemas import IngestionRequest, IngestionRunRow
from telepromos.services import enqueue_ingestion_run, retry_ingestion_run
from telepromos.telegram_auth import get_current_admin_user

router = APIRouter(prefix="/api/admin/ingestion", tags=["admin-ingestion"])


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
        .order_by(DealIngestionRun.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [IngestionRunRow.from_run(run) for run in result.scalars().all()]


@router.post(
    "/run",
    response_model=IngestionRunRow,
    status_code=status.HTTP_202_ACCEPTED,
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
        if await session.get(DealSource, source_id) is None:
            raise HTTPException(status_code=404, detail="Source not found")

    run = await enqueue_ingestion_run(
        session,
        trigger="manual",
        posts_limit=payload.posts_limit,
        source_id=source_id,
        notify=payload.notify,
    )
    return IngestionRunRow.from_run(run)


@router.post(
    "/runs/{run_id}/retry",
    response_model=IngestionRunRow,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(get_current_admin_user)],
)
async def retry_run(
    run_id: UUID,
    session: AsyncSession = Depends(get_db_session),
):
    try:
        run = await retry_ingestion_run(session, run_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Run not found")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return IngestionRunRow.from_run(run)
