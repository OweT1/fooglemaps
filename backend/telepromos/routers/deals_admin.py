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
from telepromos.schemas import AdminDealDetail, AdminDealLocationRow, AdminDealRow, AdminSourceRow, DealUpdate, IngestionRequest, IngestionRunRow
from telepromos.services import enqueue_ingestion_run, reingest_deal_post, sync_deal_sources_from_config
from telepromos.telegram_auth import get_current_admin_user

router = APIRouter(prefix="/api/admin/deals", tags=["admin-deals"])


_location_geometry = cast(
    DealLocation.geom,
    Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
)


def _deal_uuid(deal_id: str) -> UUID:
    try:
        return UUID(deal_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Deal not found")


def _geom_from_coords(lat, lng):
    if lat is None or lng is None:
        return None
    return WKTElement(f"POINT({lng} {lat})", srid=4326)


async def _get_admin_deal(session: AsyncSession, deal_id: str):
    deal_uuid = _deal_uuid(deal_id)
    result = await session.execute(
        select(Deal, DealPost.shortcode)
        .outerjoin(DealPost, DealPost.id == Deal.source_post_id)
        .where(Deal.id == deal_uuid)
    )
    row = result.first()
    if not row:
        raise HTTPException(status_code=404, detail="Deal not found")
    deal, source_shortcode = row
    return deal_uuid, deal, source_shortcode


async def _load_locations(session: AsyncSession, deal_ids: list[UUID]):
    if not deal_ids:
        return {}
    result = await session.execute(
        select(
            DealLocation,
            geo_func.ST_Y(_location_geometry).label("lat"),
            geo_func.ST_X(_location_geometry).label("lng"),
        )
        .where(DealLocation.deal_id.in_(deal_ids))
        .order_by(DealLocation.deal_id.asc(), DealLocation.created_at.asc())
    )
    grouped: dict[UUID, list] = {deal_id: [] for deal_id in deal_ids}
    for loc, lat, lng in result.all():
        grouped.setdefault(loc.deal_id, []).append((loc, lat, lng))
    return grouped


def _serialize(
    deal: Deal,
    source_shortcode,
    location_rows: list,
) -> AdminDealDetail:
    locations = [
        AdminDealLocationRow(
            id=str(loc.id),
            venue_name=loc.venue_name,
            address=loc.address,
            lat=float(lat) if lat is not None else None,
            lng=float(lng) if lng is not None else None,
            place_id=loc.place_id,
        )
        for loc, lat, lng in location_rows
    ]
    primary = location_rows[0] if location_rows else None
    lat = primary[1] if primary else None
    lng = primary[2] if primary else None
    primary_loc = primary[0] if primary else None
    return AdminDealDetail(
        id=str(deal.id),
        title=deal.title,
        description=deal.description,
        venue_name=(primary_loc.venue_name if primary_loc else None) or deal.venue_name,
        category=deal.category or "others",
        address=(
            "Multiple Locations"
            if len(locations) > 1
            else (primary_loc.address if primary_loc else None)
        ),
        lat=float(lat) if lat is not None else None,
        lng=float(lng) if lng is not None else None,
        locations=locations,
        location_count=len(locations),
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
    stmt = select(Deal, DealPost.shortcode).outerjoin(
        DealPost, DealPost.id == Deal.source_post_id
    )

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Deal.title.ilike(pattern),
                Deal.venue_name.ilike(pattern),
                Deal.locations.any(
                    or_(
                        DealLocation.venue_name.ilike(pattern),
                        DealLocation.address.ilike(pattern),
                    )
                ),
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
    deal_rows = result.all()
    locations = await _load_locations(session, [deal.id for deal, _ in deal_rows])
    return [
        _serialize(deal, source_shortcode, locations.get(deal.id, []))
        for deal, source_shortcode in deal_rows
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
    _, deal, source_shortcode = await _get_admin_deal(session, deal_id)
    locations = await _load_locations(session, [deal.id])
    return _serialize(deal, source_shortcode, locations.get(deal.id, []))


@router.patch("/{deal_id}", response_model=AdminDealDetail, dependencies=[Depends(get_current_admin_user)])
async def update_admin_deal(
    deal_id: str,
    payload: DealUpdate,
    session: AsyncSession = Depends(get_db_session),
):
    deal_uuid, deal, source_shortcode = await _get_admin_deal(session, deal_id)
    provided = payload.model_dump(exclude_unset=True)
    values = dict(provided)
    locations_payload = values.pop("locations", None)
    address = values.pop("address", None)
    lat = values.pop("lat", None)
    lng = values.pop("lng", None)
    venue_name = values.get("venue_name")

    effective_from = values.get("valid_from", deal.valid_from)
    effective_until = values.get("valid_until", deal.valid_until)
    if effective_from and effective_until and effective_from > effective_until:
        raise HTTPException(status_code=400, detail="valid_from must be before valid_until")

    if locations_payload is not None:
        existing_locs = (
            await session.execute(
                select(DealLocation).where(DealLocation.deal_id == deal.id)
            )
        ).scalars().all()
        for loc in existing_locs:
            await session.delete(loc)
        await session.flush()
        for item in locations_payload:
            item_values = item if isinstance(item, dict) else item.model_dump()
            session.add(
                DealLocation(
                    deal_id=deal.id,
                    venue_name=(item_values.get("venue_name") or deal.venue_name)[:500],
                    address=item_values.get("address"),
                    place_id=item_values.get("place_id"),
                    geom=_geom_from_coords(item_values.get("lat"), item_values.get("lng")),
                )
            )
    elif "lat" in provided or venue_name is not None or "address" in provided:
        loc_result = await session.execute(
            select(DealLocation)
            .where(DealLocation.deal_id == deal.id)
            .order_by(DealLocation.created_at.asc())
        )
        loc = loc_result.scalars().first()
        if loc is None:
            loc = DealLocation(deal_id=deal.id)
            session.add(loc)
        if "lat" in provided:
            loc.geom = _geom_from_coords(lat, lng)
        if venue_name is not None:
            loc.venue_name = venue_name[:500]
        if "address" in provided:
            loc.address = address

    for key, value in values.items():
        if key == "address":
            # stored on deal_locations
            continue
        setattr(deal, key, value)

    await session.commit()
    await session.refresh(deal)
    locations = await _load_locations(session, [deal.id])
    return _serialize(deal, source_shortcode, locations.get(deal.id, []))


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
