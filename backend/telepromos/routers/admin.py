from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from commons import settings
from commons.db import get_db_session
from telepromos.schemas import DealRow, DealSourceRow, DealPostRow, AdminOverview, TelegramUserRow
from telepromos.models import Deal, DealPost, DealSource, TelegramUser

router = APIRouter(prefix="/api/admin", tags=["admin"])


def require_admin(x_admin_secret: str | None = Header(default=None, alias="X-Admin-Secret")) -> None:
    expected = settings.telegram_webhook_secret
    if not expected or not x_admin_secret or x_admin_secret != expected:
        raise HTTPException(status_code=404, detail="Not found")


@router.get("/overview", response_model=AdminOverview, dependencies=[Depends(require_admin)])
async def admin_overview(session: AsyncSession = Depends(get_db_session)):
    async def count(model):
        res = await session.execute(select(func.count()).select_from(model))
        return int(res.scalar_one())

    return AdminOverview(
        now_utc=datetime.now(timezone.utc),
        counts={
            "deal_sources": await count(DealSource),
            "deal_posts": await count(DealPost),
            "deals": await count(Deal),
            "telegram_users": await count(TelegramUser),
        },
    )


@router.get("/sources", response_model=list[DealSourceRow], dependencies=[Depends(require_admin)])
async def admin_sources(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db_session),
):
    res = await session.execute(
        select(DealSource).order_by(DealSource.created_at.desc()).limit(limit).offset(offset)
    )
    return [
        DealSourceRow(
            id=str(s.id),
            username=s.username,
            media_source=s.media_source,
            is_active=s.is_active,
            last_checked_at=s.last_checked_at,
            created_at=s.created_at,
        )
        for s in res.scalars().all()
    ]


@router.get("/posts", response_model=list[DealPostRow], dependencies=[Depends(require_admin)])
async def admin_posts(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db_session),
):
    res = await session.execute(
        select(DealPost).order_by(DealPost.created_at.desc()).limit(limit).offset(offset)
    )
    return [
        DealPostRow(
            id=str(p.id),
            source_id=str(p.source_id),
            shortcode=p.shortcode,
            caption=p.caption,
            taken_at=p.taken_at,
            location_name=p.location_name,
            lat=p.lat,
            lng=p.lng,
            ingest_status=p.ingest_status,
            duplicate_of_deal_id=str(p.duplicate_of_deal_id) if p.duplicate_of_deal_id else None,
            dedupe_reason=p.dedupe_reason,
            dedupe_confidence=p.dedupe_confidence,
            created_at=p.created_at,
        )
        for p in res.scalars().all()
    ]


@router.get("/deals", response_model=list[DealRow], dependencies=[Depends(require_admin)])
async def admin_deals(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db_session),
):
    res = await session.execute(
        select(Deal).order_by(Deal.created_at.desc()).limit(limit).offset(offset)
    )
    return [
        DealRow(
            id=str(d.id),
            title=d.title,
            venue_name=d.venue_name,
            category=d.category or "others",
            address=d.address,
            discount_text=d.discount_text,
            pct_off=d.pct_off,
            valid_from=d.valid_from,
            valid_until=d.valid_until,
            source_post_id=str(d.source_post_id) if d.source_post_id else None,
            created_at=d.created_at,
        )
        for d in res.scalars().all()
    ]


@router.get("/telegram-users", response_model=list[TelegramUserRow], dependencies=[Depends(require_admin)])
async def admin_telegram_users(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db_session),
):
    res = await session.execute(
        select(TelegramUser).order_by(TelegramUser.created_at.desc()).limit(limit).offset(offset)
    )
    return [
        TelegramUserRow(
            id=str(u.id),
            telegram_id=u.telegram_id,
            chat_id=u.chat_id,
            username=u.username,
            first_name=u.first_name,
            notify_enabled=u.notify_enabled,
            created_at=u.created_at,
        )
        for u in res.scalars().all()
    ]
