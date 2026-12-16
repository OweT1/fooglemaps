from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from commons.db import get_db_session
from telepromos.models import Deal, DealBookmark, DealLocation, TelegramUser
from telepromos.schemas import BookmarkState, GeoJSONFeatureCollection
from telepromos.services.deals_geo import DEAL_FEATURE_COLUMNS, deal_feature_from_row
from telepromos.telegram_auth import get_current_telegram_user

router = APIRouter(prefix="/api/me/bookmarks", tags=["bookmarks"])


@router.get("", response_model=GeoJSONFeatureCollection)
async def list_bookmarks(
    user: TelegramUser = Depends(get_current_telegram_user),
    session: AsyncSession = Depends(get_db_session),
):
    stmt = (
        select(*DEAL_FEATURE_COLUMNS, DealBookmark.created_at.label("bookmarked_at"))
        .join(DealBookmark, DealBookmark.deal_id == Deal.id)
        .outerjoin(DealLocation, DealLocation.deal_id == Deal.id)
        .where(DealBookmark.telegram_user_id == user.id)
        .order_by(DealBookmark.created_at.desc(), Deal.created_at.desc(), DealLocation.created_at.asc())
    )
    rows = (await session.execute(stmt)).all()
    features = [
        deal_feature_from_row(
            row,
            extra_properties={"bookmarked_at": row.bookmarked_at.isoformat()},
        )
        for row in rows
    ]
    return GeoJSONFeatureCollection(features=features)


@router.put("/{deal_id}", response_model=BookmarkState)
async def add_bookmark(
    deal_id: str,
    user: TelegramUser = Depends(get_current_telegram_user),
    session: AsyncSession = Depends(get_db_session),
):
    try:
        deal_uuid = UUID(deal_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Deal not found")

    deal = await session.get(Deal, deal_uuid)
    if deal is None:
        raise HTTPException(status_code=404, detail="Deal not found")

    stmt = (
        insert(DealBookmark)
        .values(telegram_user_id=user.id, deal_id=deal_uuid)
        .on_conflict_do_nothing(index_elements=["telegram_user_id", "deal_id"])
        .returning(DealBookmark.created_at)
    )
    created_at = (await session.execute(stmt)).scalar_one_or_none()
    if created_at is None:
        created_at = await session.scalar(
            select(DealBookmark.created_at).where(
                DealBookmark.telegram_user_id == user.id,
                DealBookmark.deal_id == deal_uuid,
            )
        )
    await session.commit()
    return BookmarkState(deal_id=str(deal_uuid), bookmarked=True, bookmarked_at=created_at)


@router.delete("/{deal_id}", status_code=204)
async def remove_bookmark(
    deal_id: str,
    user: TelegramUser = Depends(get_current_telegram_user),
    session: AsyncSession = Depends(get_db_session),
):
    try:
        deal_uuid = UUID(deal_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Deal not found")

    await session.execute(
        delete(DealBookmark).where(
            DealBookmark.telegram_user_id == user.id,
            DealBookmark.deal_id == deal_uuid,
        )
    )
    await session.commit()
    return Response(status_code=204)
