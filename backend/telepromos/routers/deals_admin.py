from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from geoalchemy2 import Geometry, functions as geo_func
from sqlalchemy import cast, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from commons.db import get_db_session
from telepromos.helpers import build_point_wkt, utc_now
from telepromos.models import Deal, DealBrand, DealBrandLocation, DealIngestionRun, DealLocation, DealPost, DealSource
from telepromos.schemas import AdminBrandLocationRow, AdminDealDetail, AdminDealLocationRow, AdminDealRow, AdminSourceRow, DealUpdate, IngestionAction, IngestionRequest, IngestionRunRow
from telepromos.services import enqueue_ingestion_run, sync_deal_sources_from_config
from telepromos.telegram_auth import get_current_admin_user

router = APIRouter(prefix="/api/admin/deals", tags=["admin-deals"])


_location_geometry = cast(
    DealLocation.geom,
    Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
)
_brand_location_geometry = cast(
    DealBrandLocation.geom,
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
        select(Deal, DealPost, DealBrand.canonical_name.label("brand_name"))
        .outerjoin(DealPost, DealPost.id == Deal.source_post_id)
        .outerjoin(DealBrand, DealBrand.id == Deal.brand_id)
        .where(Deal.id == deal_uuid)
    )
    row = result.first()
    if not row:
        raise HTTPException(status_code=404, detail="Deal not found")
    deal, source_post, brand_name = row
    return deal_uuid, deal, source_post, brand_name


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


async def _load_post_jobs(
    session: AsyncSession, post_ids: list[UUID]
) -> dict[UUID, list[DealIngestionRun]]:
    unique_ids = [post_id for post_id in dict.fromkeys(post_ids) if post_id is not None]
    if not unique_ids:
        return {}
    result = await session.execute(
        select(DealIngestionRun)
        .where(DealIngestionRun.deal_post_id.in_(unique_ids))
        .order_by(DealIngestionRun.created_at.desc())
    )
    grouped: dict[UUID, list[DealIngestionRun]] = {post_id: [] for post_id in unique_ids}
    for run in result.scalars().all():
        if run.deal_post_id in grouped and len(grouped[run.deal_post_id]) < 5:
            grouped[run.deal_post_id].append(run)
    return grouped


def _serialize(
    deal: Deal,
    source_post: DealPost | None,
    location_rows: list,
    brand_name: str | None = None,
    post_jobs: list[DealIngestionRun] | None = None,
) -> AdminDealDetail:
    locations = [
        AdminDealLocationRow(
            id=str(loc.id),
            brand_location_id=str(loc.brand_location_id) if loc.brand_location_id else None,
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
        brand_id=str(deal.brand_id) if deal.brand_id else None,
        brand_name=brand_name,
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
        source_post_shortcode=source_post.shortcode if source_post else None,
        source_post_url=(
            f"https://www.instagram.com/p/{source_post.shortcode}/" if source_post else None
        ),
        source_post_ingest_status=source_post.ingest_status if source_post else None,
        source_post_caption=source_post.caption if source_post else None,
        source_post_raw_json=source_post.raw_json if source_post else None,
        source_post_taken_at=source_post.taken_at if source_post else None,
        source_post_location_name=source_post.location_name if source_post else None,
        source_post_lat=source_post.lat if source_post else None,
        source_post_lng=source_post.lng if source_post else None,
        source_post_dedupe_reason=source_post.dedupe_reason if source_post else None,
        source_post_dedupe_confidence=source_post.dedupe_confidence if source_post else None,
        source_post_duplicate_of_deal_id=(
            str(source_post.duplicate_of_deal_id)
            if source_post and source_post.duplicate_of_deal_id
            else None
        ),
        source_post_jobs=[IngestionRunRow.from_run(run) for run in (post_jobs or [])],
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
        select(Deal, DealPost, DealBrand.canonical_name.label("brand_name"))
        .outerjoin(DealPost, DealPost.id == Deal.source_post_id)
        .outerjoin(DealBrand, DealBrand.id == Deal.brand_id)
    )

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Deal.title.ilike(pattern),
                Deal.venue_name.ilike(pattern),
                DealBrand.canonical_name.ilike(pattern),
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

    now = utc_now()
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
    locations = await _load_locations(session, [deal.id for deal, *_ in deal_rows])
    post_jobs = await _load_post_jobs(
        session, [source_post.id for _, source_post, _ in deal_rows if source_post]
    )
    return [
        _serialize(
            deal,
            source_post,
            locations.get(deal.id, []),
            brand_name,
            post_jobs.get(source_post.id, []) if source_post else [],
        )
        for deal, source_post, brand_name in deal_rows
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
    _, deal, source_post, brand_name = await _get_admin_deal(session, deal_id)
    locations = await _load_locations(session, [deal.id])
    post_jobs = await _load_post_jobs(session, [source_post.id] if source_post else [])
    return _serialize(
        deal,
        source_post,
        locations.get(deal.id, []),
        brand_name,
        post_jobs.get(source_post.id, []) if source_post else [],
    )


@router.get(
    "/{deal_id}/brand-locations",
    response_model=list[AdminBrandLocationRow],
    dependencies=[Depends(get_current_admin_user)],
)
async def get_admin_deal_brand_locations(
    deal_id: str,
    session: AsyncSession = Depends(get_db_session),
):
    _, deal, _source_post, _brand_name = await _get_admin_deal(session, deal_id)
    if not deal.brand_id:
        return []

    loc_rows = await session.execute(
        select(
            DealLocation.id,
            DealLocation.brand_location_id,
        ).where(DealLocation.deal_id == deal.id)
    )
    included_by_brand_location: dict[UUID, str] = {}
    for deal_location_id, brand_location_id in loc_rows.all():
        if brand_location_id:
            included_by_brand_location[brand_location_id] = str(deal_location_id)

    result = await session.execute(
        select(
            DealBrandLocation,
            geo_func.ST_Y(_brand_location_geometry).label("lat"),
            geo_func.ST_X(_brand_location_geometry).label("lng"),
        )
        .where(
            DealBrandLocation.brand_id == deal.brand_id,
            DealBrandLocation.is_active.is_(True),
        )
        .order_by(DealBrandLocation.created_at.asc(), DealBrandLocation.id.asc())
    )

    rows: list[AdminBrandLocationRow] = []
    for loc, lat, lng in result.all():
        deal_location_id = included_by_brand_location.get(loc.id)
        rows.append(
            AdminBrandLocationRow(
                id=str(loc.id),
                venue_name=loc.venue_name,
                address=loc.address,
                lat=float(lat) if lat is not None else None,
                lng=float(lng) if lng is not None else None,
                place_id=loc.place_id,
                is_active=bool(loc.is_active),
                included=deal_location_id is not None,
                deal_location_id=deal_location_id,
            )
        )
    return rows


@router.patch("/{deal_id}", response_model=AdminDealDetail, dependencies=[Depends(get_current_admin_user)])
async def update_admin_deal(
    deal_id: str,
    payload: DealUpdate,
    session: AsyncSession = Depends(get_db_session),
):
    deal_uuid, deal, source_post, brand_name = await _get_admin_deal(session, deal_id)
    provided = payload.model_dump(exclude_unset=True)
    values = dict(provided)
    selected_brand_location_ids = values.pop("selected_brand_location_ids", None)
    locations_payload = values.pop("locations", None)
    address = values.pop("address", None)
    lat = values.pop("lat", None)
    lng = values.pop("lng", None)
    venue_name = values.get("venue_name")

    effective_from = values.get("valid_from", deal.valid_from)
    effective_until = values.get("valid_until", deal.valid_until)
    if effective_from and effective_until and effective_from > effective_until:
        raise HTTPException(status_code=400, detail="valid_from must be before valid_until")

    if selected_brand_location_ids is not None:
        if not deal.brand_id:
            raise HTTPException(status_code=400, detail="Deal has no brand to select locations from")
        parsed_ids: list[UUID] = []
        for raw in selected_brand_location_ids:
            try:
                parsed_ids.append(UUID(str(raw)))
            except ValueError:
                raise HTTPException(status_code=400, detail=f"Invalid brand location id: {raw}")
        brand_rows = (
            await session.execute(
                select(DealBrandLocation)
                .where(
                    DealBrandLocation.brand_id == deal.brand_id,
                    DealBrandLocation.id.in_(parsed_ids),
                    DealBrandLocation.is_active.is_(True),
                )
            )
        ).scalars().all()
        by_id = {row.id: row for row in brand_rows}
        missing = [str(i) for i in parsed_ids if i not in by_id]
        if missing:
            raise HTTPException(status_code=400, detail=f"Unknown brand locations for deal brand: {missing[0]}")

        existing_locs = (
            await session.execute(select(DealLocation).where(DealLocation.deal_id == deal.id))
        ).scalars().all()
        for loc in existing_locs:
            await session.delete(loc)
        await session.flush()
        for loc_id in parsed_ids:
            src = by_id[loc_id]
            session.add(
                DealLocation(
                    deal_id=deal.id,
                    brand_location_id=src.id,
                    venue_name=src.venue_name,
                    address=src.address,
                    place_id=src.place_id,
                    geom=src.geom,
                )
            )
        # Manual locations (not tied to brand cache) can be appended via locations payload.
        for item in (locations_payload or []):
            item_values = item if isinstance(item, dict) else item.model_dump()
            if item_values.get("brand_location_id"):
                continue
            has_any = any(item_values.get(k) not in (None, "") for k in ("venue_name", "address", "lat", "lng"))
            if not has_any:
                continue
            session.add(
                DealLocation(
                    deal_id=deal.id,
                    brand_location_id=None,
                    venue_name=((item_values.get("venue_name") or deal.venue_name) or "")[:500] or None,
                    address=item_values.get("address"),
                    place_id=item_values.get("place_id"),
                    geom=build_point_wkt(item_values.get("lat"), item_values.get("lng")),
                )
            )

    elif locations_payload is not None:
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
            brand_location_id = item_values.get("brand_location_id")
            parsed_brand_location_id = UUID(str(brand_location_id)) if brand_location_id else None
            session.add(
                DealLocation(
                    deal_id=deal.id,
                    brand_location_id=parsed_brand_location_id,
                    venue_name=(item_values.get("venue_name") or deal.venue_name)[:500],
                    address=item_values.get("address"),
                    place_id=item_values.get("place_id"),
                    geom=build_point_wkt(item_values.get("lat"), item_values.get("lng")),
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
            loc.geom = build_point_wkt(lat, lng)
        if venue_name is not None:
            loc.venue_name = venue_name[:500]
        if "address" in provided:
            loc.address = address

    for key, value in values.items():
        if key == "address":
            continue
        setattr(deal, key, value)

    await session.commit()
    await session.refresh(deal)
    locations = await _load_locations(session, [deal.id])
    post_jobs = await _load_post_jobs(session, [source_post.id] if source_post else [])
    return _serialize(
        deal,
        source_post,
        locations.get(deal.id, []),
        brand_name,
        post_jobs.get(source_post.id, []) if source_post else [],
    )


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


async def _get_deal_post_for_action(deal_id: str, session: AsyncSession) -> tuple[Deal, DealPost]:
    deal_uuid = _deal_uuid(deal_id)
    deal = await session.get(Deal, deal_uuid)
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    if not deal.source_post_id:
        raise HTTPException(status_code=400, detail="Deal has no source post")

    result = await session.execute(
        select(DealPost)
        .options(selectinload(DealPost.source))
        .where(DealPost.id == deal.source_post_id)
    )
    post = result.scalar_one_or_none()
    if not post:
        raise HTTPException(status_code=404, detail="Source post not found")
    return deal, post


async def _queue_post_action_run(
    deal_id: str, session: AsyncSession, action: str
) -> IngestionRunRow:
    _deal, post = await _get_deal_post_for_action(deal_id, session)
    run = await enqueue_ingestion_run(
        session,
        trigger="manual",
        action=action,
        source_id=post.source_id,
        deal_post_id=post.id,
        notify=False,
    )
    return IngestionRunRow.from_run(run)


@router.post(
    "/{deal_id}/rescrape",
    response_model=IngestionRunRow,
    status_code=202,
    dependencies=[Depends(get_current_admin_user)],
)
async def rescrape_deal_post_from_instagram(
    deal_id: str,
    session: AsyncSession = Depends(get_db_session),
):
    return await _queue_post_action_run(deal_id, session, IngestionAction.RESCRAPE.value)


@router.post(
    "/{deal_id}/reextract",
    response_model=IngestionRunRow,
    status_code=202,
    dependencies=[Depends(get_current_admin_user)],
)
async def reextract_deal_post_from_stored_data(
    deal_id: str,
    session: AsyncSession = Depends(get_db_session),
):
    return await _queue_post_action_run(deal_id, session, IngestionAction.REEXTRACT.value)


@router.post(
    "/{deal_id}/reingest",
    response_model=IngestionRunRow,
    status_code=202,
    dependencies=[Depends(get_current_admin_user)],
)
async def reingest_deal(
    deal_id: str,
    session: AsyncSession = Depends(get_db_session),
):
    return await _queue_post_action_run(deal_id, session, IngestionAction.REINGEST.value)
