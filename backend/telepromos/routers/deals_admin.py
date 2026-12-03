from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from geoalchemy2 import Geometry, functions as geo_func
from geoalchemy2.elements import WKTElement
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import cast, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from commons import settings
from commons.db import get_db_session
from telepromos.models import Deal, DealPost, DealSource
from telepromos.notifier import notify_new_deals
from telepromos.schemas import AdminDealDetail, AdminDealRow, DealUpdate
from telepromos.services import ingest_source_posts, sync_deal_sources_from_config
from telepromos.telegram_auth import get_current_admin_user

router = APIRouter(prefix="/api/admin/deals", tags=["admin-deals"])

_geom_as_geometry = cast(
    Deal.geom,
    Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
)


class IngestionRequest(BaseModel):
    source_id: str | None = None
    posts_limit: int = Field(default=settings.posts_per_creator, ge=1, le=50)
    notify: bool = True


class AdminSourceRow(BaseModel):
    id: str
    username: str
    media_source: str
    is_active: bool
    last_checked_at: datetime | None = None


class IngestionResult(BaseModel):
    source_id: str
    username: str
    media_source: str
    new_deals: int
    error: str | None = None


class IngestionResponse(BaseModel):
    ingested: dict[str, int]
    sources: list[IngestionResult]
    total_new_deals: int
    notified: bool


def _deal_uuid(deal_id: str) -> UUID:
    try:
        return UUID(deal_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Deal not found")


async def _get_admin_deal(session: AsyncSession, deal_id: str):
    deal_uuid = _deal_uuid(deal_id)
    result = await session.execute(
        select(
            Deal,
            DealPost.shortcode,
            geo_func.ST_Y(_geom_as_geometry).label("lat"),
            geo_func.ST_X(_geom_as_geometry).label("lng"),
        )
        .outerjoin(DealPost, DealPost.id == Deal.source_post_id)
        .where(Deal.id == deal_uuid)
    )
    row = result.first()
    if not row:
        raise HTTPException(status_code=404, detail="Deal not found")
    return deal_uuid, row


def _serialize(deal: Deal, lat, lng, source_shortcode) -> AdminDealDetail:
    return AdminDealDetail(
        id=str(deal.id),
        title=deal.title,
        description=deal.description,
        venue_name=deal.venue_name,
        category=deal.category or "others",
        address=deal.address,
        lat=float(lat) if lat is not None else None,
        lng=float(lng) if lng is not None else None,
        discount_text=deal.discount_text,
        pct_off=deal.pct_off,
        valid_from=deal.valid_from,
        valid_until=deal.valid_until,
        terms=deal.terms,
        source_post_id=str(deal.source_post_id) if deal.source_post_id else None,
        source_post_url=(
            f"https://www.instagram.com/p/{source_shortcode}/" if source_shortcode else None
        ),
        created_at=deal.created_at,
        updated_at=deal.updated_at,
    )


@router.get("", response_model=list[AdminDealRow], dependencies=[Depends(get_current_admin_user)])
async def list_admin_deals(
    q: str | None = Query(None),
    status: Literal["all", "active", "upcoming", "expired"] = Query("all"),
    category: Literal["food", "skincare", "others", "new_openings"] | None = Query(None),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db_session),
):
    stmt = select(
        Deal,
        DealPost.shortcode,
        geo_func.ST_Y(_geom_as_geometry).label("lat"),
        geo_func.ST_X(_geom_as_geometry).label("lng"),
    ).outerjoin(DealPost, DealPost.id == Deal.source_post_id)

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Deal.title.ilike(pattern),
                Deal.venue_name.ilike(pattern),
                Deal.address.ilike(pattern),
            )
        )

    if category:
        stmt = stmt.where(Deal.category == category)

    now = datetime.now(timezone.utc)
    if status == "active":
        stmt = stmt.where(
            or_(Deal.valid_from.is_(None), Deal.valid_from <= now),
            or_(Deal.valid_until.is_(None), Deal.valid_until >= now),
        )
    elif status == "upcoming":
        stmt = stmt.where(Deal.valid_from > now)
    elif status == "expired":
        stmt = stmt.where(Deal.valid_until < now)

    result = await session.execute(
        stmt.order_by(Deal.created_at.desc()).limit(limit).offset(offset)
    )
    return [
        _serialize(deal, lat, lng, source_shortcode)
        for deal, source_shortcode, lat, lng in result.all()
    ]


@router.get("/sources", response_model=list[AdminSourceRow], dependencies=[Depends(get_current_admin_user)])
async def list_admin_deal_sources(
    limit: int = Query(200, ge=1, le=200),
    session: AsyncSession = Depends(get_db_session),
):
    await sync_deal_sources_from_config(session)
    result = await session.execute(
        select(DealSource).order_by(DealSource.is_active.desc(), DealSource.username.asc()).limit(limit)
    )
    return [
        AdminSourceRow(
            id=str(source.id),
            username=source.username,
            media_source=source.media_source,
            is_active=source.is_active,
            last_checked_at=source.last_checked_at,
        )
        for source in result.scalars().all()
    ]


@router.get("/{deal_id}", response_model=AdminDealDetail, dependencies=[Depends(get_current_admin_user)])
async def get_admin_deal(
    deal_id: str,
    session: AsyncSession = Depends(get_db_session),
):
    _, row = await _get_admin_deal(session, deal_id)
    deal, source_shortcode, lat, lng = row
    return _serialize(deal, lat, lng, source_shortcode)


@router.patch("/{deal_id}", response_model=AdminDealDetail, dependencies=[Depends(get_current_admin_user)])
async def update_admin_deal(
    deal_id: str,
    payload: DealUpdate,
    session: AsyncSession = Depends(get_db_session),
):
    deal_uuid, _ = await _get_admin_deal(session, deal_id)
    deal = await session.get(Deal, deal_uuid)
    values = payload.model_dump(exclude_unset=True)

    effective_from = values.get("valid_from", deal.valid_from)
    effective_until = values.get("valid_until", deal.valid_until)
    if effective_from and effective_until and effective_from > effective_until:
        raise HTTPException(status_code=400, detail="valid_from must be before valid_until")

    if "lat" in values:
        lat = values.pop("lat")
        lng = values.pop("lng")
        if lat is None or lng is None:
            deal.geom = None
        else:
            deal.geom = WKTElement(f"POINT({lng} {lat})", srid=4326)

    for key, value in values.items():
        setattr(deal, key, value)

    await session.commit()
    await session.refresh(deal)
    _, row = await _get_admin_deal(session, deal_id)
    updated_deal, source_shortcode, lat, lng = row
    return _serialize(updated_deal, lat, lng, source_shortcode)


@router.post("/ingest", response_model=IngestionResponse, dependencies=[Depends(get_current_admin_user)])
async def ingest_admin_deals(
    payload: IngestionRequest,
    session: AsyncSession = Depends(get_db_session),
):
    await sync_deal_sources_from_config(session)

    if payload.source_id:
        try:
            source_uuid = UUID(payload.source_id)
        except ValueError:
            raise HTTPException(status_code=404, detail="Source not found")
        source = await session.get(DealSource, source_uuid)
        if not source:
            raise HTTPException(status_code=404, detail="Source not found")
        sources = [source]
    else:
        result = await session.execute(
            select(DealSource)
            .where(DealSource.is_active == True)  # noqa: E712
            .order_by(DealSource.username.asc())
        )
        sources = result.scalars().all()

    counts: dict[str, int] = {}
    results: list[IngestionResult] = []
    new_deals: list[Deal] = []

    for source in sources:
        if source.media_source != "instagram":
            results.append(
                IngestionResult(
                    source_id=str(source.id),
                    username=source.username,
                    media_source=source.media_source,
                    new_deals=0,
                    error=f"Unsupported media source: {source.media_source}",
                )
            )
            continue

        try:
            source_deals = await ingest_source_posts(
                source, session, posts_limit=payload.posts_limit
            )
            counts[source.username] = len(source_deals)
            new_deals.extend(source_deals)
            results.append(
                IngestionResult(
                    source_id=str(source.id),
                    username=source.username,
                    media_source=source.media_source,
                    new_deals=len(source_deals),
                )
            )
        except Exception as exc:
            logger.exception("Admin ingestion failed for source {}", source.username)
            await session.rollback()
            await sync_deal_sources_from_config(session)
            counts[source.username] = 0
            results.append(
                IngestionResult(
                    source_id=str(source.id),
                    username=source.username,
                    media_source=source.media_source,
                    new_deals=0,
                    error=str(exc),
                )
            )

    await session.commit()
    notified = bool(new_deals and payload.notify)
    if notified:
        await notify_new_deals(session, new_deals)

    return IngestionResponse(
        ingested=counts,
        sources=results,
        total_new_deals=len(new_deals),
        notified=notified,
    )
