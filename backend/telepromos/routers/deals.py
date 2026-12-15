from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from geoalchemy2 import functions as geo_func
from sqlalchemy import cast, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from commons.db import get_db_session
from commons.logger import logger
from telepromos.models import Deal, DealLocation, DealPost, DealSource
from telepromos.schemas import DealDetail, DealLocationRow, DealSourceCredit, GeoJSONFeatureCollection
from telepromos.services.deals_geo import (
    DEAL_FEATURE_COLUMNS,
    DEAL_LOCATION_GEOMETRY,
    deal_feature_from_row,
)

router = APIRouter(tags=["deals"])


@router.get("", response_model=GeoJSONFeatureCollection)
async def list_deals(
    active_only: bool = Query(True),
    bbox: str = Query(None, description="minLng,minLat,maxLng,maxLat"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db_session),
):
    logger.debug(
        "Listing deals: active_only={}, bbox={}, limit={}, offset={}",
        active_only,
        bbox,
        limit,
        offset,
    )

    stmt = select(*DEAL_FEATURE_COLUMNS).join(DealLocation, DealLocation.deal_id == Deal.id)

    if active_only:
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        stmt = stmt.where(
            or_(
                Deal.valid_until.is_(None),
                Deal.valid_until >= now,
            )
        )
        stmt = stmt.where(
            or_(
                Deal.valid_from.is_(None),
                Deal.valid_from <= now,
            )
        )

    if bbox:
        parts = [float(p) for p in bbox.split(",")]
        if len(parts) != 4:
            raise HTTPException(status_code=400, detail="bbox must be minLng,minLat,maxLng,maxLat")
        min_lng, min_lat, max_lng, max_lat = parts
        envelope = geo_func.ST_MakeEnvelope(min_lng, min_lat, max_lng, max_lat, 4326)
        stmt = stmt.where(geo_func.ST_Within(DEAL_LOCATION_GEOMETRY, envelope))

    stmt = (
        stmt.order_by(Deal.valid_until.asc().nullslast(), Deal.created_at.desc())
        .limit(limit)
        .offset(offset)
    )

    result = await session.execute(stmt)
    rows = result.all()

    features = [deal_feature_from_row(row) for row in rows]
    return GeoJSONFeatureCollection(features=features)


@router.get("/sources", response_model=list[DealSourceCredit])
async def list_deal_sources(session: AsyncSession = Depends(get_db_session)):
    result = await session.execute(
        select(DealSource.username, DealSource.media_source)
        .where(DealSource.is_active.is_(True))
        .order_by(DealSource.media_source.asc(), DealSource.username.asc())
    )
    return [
        DealSourceCredit(username=row.username, media_source=row.media_source)
        for row in result.all()
    ]


@router.get("/{deal_id}", response_model=DealDetail)
async def get_deal(deal_id: str, session: AsyncSession = Depends(get_db_session)):
    try:
        deal_uuid = UUID(deal_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Deal not found")
    result = await session.execute(
        select(Deal, DealPost.shortcode)
        .outerjoin(DealPost, DealPost.id == Deal.source_post_id)
        .where(Deal.id == deal_uuid)
    )
    row = result.first()
    if not row:
        raise HTTPException(status_code=404, detail="Deal not found")
    deal, source_shortcode = row

    loc_result = await session.execute(
        select(
            DealLocation.id,
            DealLocation.venue_name,
            DealLocation.address,
            geo_func.ST_Y(DEAL_LOCATION_GEOMETRY).label("lat"),
            geo_func.ST_X(DEAL_LOCATION_GEOMETRY).label("lng"),
        )
        .where(DealLocation.deal_id == deal.id)
        .order_by(DealLocation.created_at.asc())
    )
    locations = [
        DealLocationRow(
            id=str(r.id),
            venue_name=r.venue_name,
            address=r.address,
            lat=float(r.lat) if r.lat is not None else None,
            lng=float(r.lng) if r.lng is not None else None,
        )
        for r in loc_result.all()
    ]

    lat = locations[0].lat if locations else None
    lng = locations[0].lng if locations else None
    venue_name = locations[0].venue_name or deal.venue_name if locations else deal.venue_name
    address = locations[0].address or deal.address if locations else deal.address

    # fallback to legacy deal geom if no location rows (pre-migration rows)
    if not locations and deal.geom:
        coord_result = await session.execute(
            select(
                geo_func.ST_Y(cast(Deal.geom, Geometry(geometry_type="POINT", srid=4326, spatial_index=False))).label("lat"),
                geo_func.ST_X(cast(Deal.geom, Geometry(geometry_type="POINT", srid=4326, spatial_index=False))).label("lng"),
            ).where(Deal.id == deal.id)
        )
        coord_row = coord_result.one()
        lng, lat = float(coord_row.lng), float(coord_row.lat)

    return DealDetail(
        id=str(deal.id),
        title=deal.title,
        description=deal.description,
        venue_name=venue_name,
        category=deal.category or "others",
        address=address,
        lat=lat,
        lng=lng,
        locations=locations,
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
    )