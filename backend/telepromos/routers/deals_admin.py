from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from geoalchemy2 import Geometry, functions as geo_func
from geoalchemy2.elements import WKTElement
from sqlalchemy import cast, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from commons.db import get_db_session
from commons.logger import logger
from telepromos.models import Deal, DealLocation, DealPost, DealSource
from telepromos.schemas import AdminDealDetail, AdminDealRow, AdminSourceRow, DealUpdate, IngestionRequest, IngestionRunRow
from telepromos.services import enqueue_ingestion_run, reingest_deal_post, sync_deal_sources_from_config
from telepromos.telegram_auth import get_current_admin_user

router = APIRouter(prefix="/api/admin/deals", tags=["admin-deals"])

_geom_as_geometry = cast(
    Deal.geom,
    Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
)
_location_geometry = cast(
    DealLocation.geom,
    Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
)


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
            geo_func.ST_Y(_location_geometry).label("lat"),
            geo_func.ST_X(_location_geometry).label("lng"),
            DealLocation.venue_name.label("location_venue_name"),
            DealLocation.address.label("location_address"),
        )
        .outerjoin(DealPost, DealPost.id == Deal.source_post_id)
        .outerjoin(DealLocation, DealLocation.deal_id == Deal.id)
        .where(Deal.id == deal_uuid)
        .order_by(DealLocation.created_at.asc())
    )
    row = result.first()
    if not row:
        raise HTTPException(status_code=404, detail="Deal not found")
    return deal_uuid, row


def _serialize(
    deal: Deal,
    lat,
    lng,
    source_shortcode,
    venue_name: str | None = None,
    address: str | None = None,
) -> AdminDealDetail:
    return AdminDealDetail(
        id=str(deal.id),
        title=deal.title,
        description=deal.description,
        venue_name=venue_name or deal.venue_name,
        category=deal.category or "others",
        address=address if address is not None else deal.address,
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
    stmt = (
        select(
            Deal,
            DealPost.shortcode,
            geo_func.ST_Y(_location_geometry).label("lat"),
            geo_func.ST_X(_location_geometry).label("lng"),
            DealLocation.venue_name.label("location_venue_name"),
            DealLocation.address.label("location_address"),
        )
        .outerjoin(DealPost, DealPost.id == Deal.source_post_id)
        .outerjoin(DealLocation, DealLocation.deal_id == Deal.id)
    )

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Deal.title.ilike(pattern),
                Deal.venue_name.ilike(pattern),
                Deal.address.ilike(pattern),
                DealLocation.venue_name.ilike(pattern),
                DealLocation.address.ilike(pattern),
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
        stmt.order_by(Deal.created_at.desc(), DealLocation.created_at.asc()).limit(limit).offset(offset)
    )
    rows = []
    seen: set[str] = set()
    for deal, source_shortcode, lat, lng, location_venue_name, location_address in result.all():
        deal_id = str(deal.id)
        if deal_id in seen:
            continue
        seen.add(deal_id)
        row = _serialize(deal, lat, lng, source_shortcode)
        if location_venue_name:
            row.venue_name = location_venue_name
        if location_address:
            row.address = location_address
        rows.append(row)
    return rows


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
    deal, source_shortcode, lat, lng, location_venue_name, location_address = row
    return _serialize(deal, lat, lng, source_shortcode, venue_name=location_venue_name, address=location_address)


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

    lat = values.pop("lat", None)
    lng = values.pop("lng", None)
    venue_name = values.get("venue_name")
    address = values.get("address")

    if "lat" in payload.model_dump(exclude_unset=True):
        geom = None
        if lat is not None and lng is not None:
            geom = WKTElement(f"POINT({lng} {lat})", srid=4326)
        deal.geom = geom
        loc_result = await session.execute(
            select(DealLocation).where(DealLocation.deal_id == deal.id).order_by(DealLocation.created_at.asc())
        )
        loc = loc_result.scalars().first()
        if loc is None:
            loc = DealLocation(deal_id=deal.id)
            session.add(loc)
        loc.geom = geom
        if venue_name is not None:
            loc.venue_name = venue_name
        if "address" in values:
            loc.address = address
    else:
        # keep primary location metadata in sync when edited
        if venue_name is not None or "address" in values:
            loc_result = await session.execute(
                select(DealLocation).where(DealLocation.deal_id == deal.id).order_by(DealLocation.created_at.asc())
            )
            loc = loc_result.scalars().first()
            if loc:
                if venue_name is not None:
                    loc.venue_name = venue_name
                if "address" in values:
                    loc.address = address

    for key, value in values.items():
        setattr(deal, key, value)

    await session.commit()
    await session.refresh(deal)
    _, row = await _get_admin_deal(session, deal_id)
    updated_deal, source_shortcode, lat_v, lng_v, location_venue_name, location_address = row
    return _serialize(updated_deal, lat_v, lng_v, source_shortcode, venue_name=location_venue_name, address=location_address)


@router.post("/ingest", response_model=IngestionRunRow, status_code=202, dependencies=[Depends(get_current_admin_user)])
async def ingest_admin_deals(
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


@router.post("/{deal_id}/reingest", dependencies=[Depends(get_current_admin_user)])
async def reingest_deal(
    deal_id: str,
    session: AsyncSession = Depends(get_db_session),
):
    deal_uuid = _deal_uuid(deal_id)
    deal = await session.get(Deal, deal_uuid)
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    if not deal.source_post_id:
        raise HTTPException(status_code=400, detail="Deal has no source post to re-ingest")

    result = await session.execute(
        select(DealPost)
        .options(selectinload(DealPost.source))
        .where(DealPost.id == deal.source_post_id)
    )
    post = result.scalar_one_or_none()
    if not post:
        raise HTTPException(status_code=404, detail="Source post not found")

    shortcode = post.shortcode
    post_id = str(post.id)
    try:
        created = await reingest_deal_post(post, session)
        await session.commit()
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        await session.rollback()
        logger.exception("Re-ingest failed for deal {} post {}", deal_id, shortcode)
        raise HTTPException(status_code=500, detail=f"Re-ingest failed: {e!r}")

    preserved = any(str(d.id) == deal_id for d in created)
    return {
        "ok": True,
        "source_post_id": post_id,
        "shortcode": shortcode,
        "deleted_and_recreated": not preserved,
        "new_deal_count": len(created),
        "new_deal_ids": [str(d.id) for d in created],
    }
