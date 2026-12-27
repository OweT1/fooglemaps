from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from geoalchemy2 import Geometry, functions as geo_func
from sqlalchemy import cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from commons.db import get_db_session
from telepromos.models import Deal, DealBrand, DealBrandLocation
from telepromos.schemas import (
    AdminBrandCreate,
    AdminBrandDetail,
    AdminBrandLocationRow,
    AdminBrandRow,
    AdminBrandUpdate,
)
from telepromos.services.brands import normalize_brand_name
from telepromos.telegram_auth import get_current_admin_user

router = APIRouter(prefix="/api/admin/brands", tags=["admin-brands"])

_brand_location_geometry = cast(
    DealBrandLocation.geom,
    Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
)


def _brand_uuid(brand_id: str) -> UUID:
    try:
        return UUID(brand_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Brand not found")


def _clean_aliases(values: list[str] | None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        if not isinstance(value, str):
            continue
        cleaned = " ".join(value.split()).strip()
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(cleaned[:500])
    return out


@router.post("", response_model=AdminBrandDetail, status_code=201, dependencies=[Depends(get_current_admin_user)])
async def create_admin_brand(
    payload: AdminBrandCreate,
    session: AsyncSession = Depends(get_db_session),
):
    canonical_name = " ".join(payload.canonical_name.split()).strip()
    if not canonical_name:
        raise HTTPException(status_code=400, detail="canonical_name cannot be empty")
    normalized = normalize_brand_name(canonical_name)
    if not normalized:
        raise HTTPException(status_code=400, detail="canonical_name produces empty normalized name")

    existing = await session.scalar(
        select(DealBrand).where(DealBrand.normalized_name == normalized[:500])
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Another brand already uses normalized name '{normalized}'",
        )

    search_query = payload.default_outlet_search_query
    if isinstance(search_query, str):
        search_query = " ".join(search_query.split()).strip() or None
    brand = DealBrand(
        canonical_name=canonical_name[:500],
        normalized_name=normalized[:500],
        aliases=_clean_aliases(payload.aliases),
        default_outlet_search_query=search_query[:1000] if search_query else None,
    )
    try:
        async with session.begin_nested():
            session.add(brand)
            await session.flush()
    except IntegrityError:
        raise HTTPException(
            status_code=409,
            detail=f"Another brand already uses normalized name '{normalized}'",
        )
    await session.commit()
    return await get_admin_brand(str(brand.id), session)


@router.get("", response_model=list[AdminBrandRow], dependencies=[Depends(get_current_admin_user)])
async def list_admin_brands(
    q: str | None = Query(None),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db_session),
):
    deal_count = (
        select(Deal.brand_id, func.count(Deal.id).label("deal_count"))
        .where(Deal.brand_id.is_not(None))
        .group_by(Deal.brand_id)
        .subquery()
    )
    location_count = (
        select(
            DealBrandLocation.brand_id,
            func.count(DealBrandLocation.id).label("location_count"),
        )
        .where(DealBrandLocation.is_active.is_(True))
        .group_by(DealBrandLocation.brand_id)
        .subquery()
    )

    stmt = (
        select(
            DealBrand,
            func.coalesce(deal_count.c.deal_count, 0).label("deal_count"),
            func.coalesce(location_count.c.location_count, 0).label("location_count"),
        )
        .outerjoin(deal_count, deal_count.c.brand_id == DealBrand.id)
        .outerjoin(location_count, location_count.c.brand_id == DealBrand.id)
    )
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                DealBrand.canonical_name.ilike(pattern),
                DealBrand.normalized_name.ilike(pattern),
                func.array_to_string(DealBrand.aliases, " ").ilike(pattern),
            )
        )

    stmt = stmt.order_by(func.coalesce(deal_count.c.deal_count, 0).desc(), DealBrand.canonical_name.asc())
    stmt = stmt.limit(limit).offset(offset)
    rows = (await session.execute(stmt)).all()
    return [
        AdminBrandRow(
            id=str(brand.id),
            canonical_name=brand.canonical_name,
            normalized_name=brand.normalized_name,
            aliases=list(brand.aliases or []),
            default_outlet_search_query=brand.default_outlet_search_query,
            locations_fetched_at=brand.locations_fetched_at,
            locations_source=brand.locations_source,
            created_at=brand.created_at,
            updated_at=brand.updated_at,
            deal_count=int(deal_count_value or 0),
            location_count=int(location_count_value or 0),
        )
        for brand, deal_count_value, location_count_value in rows
    ]


@router.get("/{brand_id}", response_model=AdminBrandDetail, dependencies=[Depends(get_current_admin_user)])
async def get_admin_brand(
    brand_id: str,
    session: AsyncSession = Depends(get_db_session),
):
    brand_uuid = _brand_uuid(brand_id)
    brand = await session.get(DealBrand, brand_uuid)
    if brand is None:
        raise HTTPException(status_code=404, detail="Brand not found")

    deal_count = await session.scalar(
        select(func.count()).select_from(Deal).where(Deal.brand_id == brand.id)
    )
    location_rows = (
        await session.execute(
            select(
                DealBrandLocation,
                geo_func.ST_Y(_brand_location_geometry).label("lat"),
                geo_func.ST_X(_brand_location_geometry).label("lng"),
            )
            .where(DealBrandLocation.brand_id == brand.id)
            .order_by(DealBrandLocation.is_active.desc(), DealBrandLocation.created_at.asc())
        )
    ).all()
    locations = [
        AdminBrandLocationRow(
            id=str(loc.id),
            venue_name=loc.venue_name,
            address=loc.address,
            lat=float(lat) if lat is not None else None,
            lng=float(lng) if lng is not None else None,
            place_id=loc.place_id,
            is_active=bool(loc.is_active),
            included=False,
            deal_location_id=None,
        )
        for loc, lat, lng in location_rows
    ]
    active_location_count = sum(1 for loc in locations if loc.is_active)
    return AdminBrandDetail(
        id=str(brand.id),
        canonical_name=brand.canonical_name,
        normalized_name=brand.normalized_name,
        aliases=list(brand.aliases or []),
        default_outlet_search_query=brand.default_outlet_search_query,
        locations_fetched_at=brand.locations_fetched_at,
        locations_source=brand.locations_source,
        created_at=brand.created_at,
        updated_at=brand.updated_at,
        deal_count=int(deal_count or 0),
        location_count=active_location_count,
        locations=locations,
    )


@router.patch("/{brand_id}", response_model=AdminBrandDetail, dependencies=[Depends(get_current_admin_user)])
async def update_admin_brand(
    brand_id: str,
    payload: AdminBrandUpdate,
    session: AsyncSession = Depends(get_db_session),
):
    brand_uuid = _brand_uuid(brand_id)
    brand = await session.get(DealBrand, brand_uuid)
    if brand is None:
        raise HTTPException(status_code=404, detail="Brand not found")

    values = payload.model_dump(exclude_unset=True)
    if "canonical_name" in values and values["canonical_name"] is not None:
        canonical_name = " ".join(values["canonical_name"].split()).strip()
        if not canonical_name:
            raise HTTPException(status_code=400, detail="canonical_name cannot be empty")
        brand.canonical_name = canonical_name[:500]
        normalized = normalize_brand_name(canonical_name)
        if not normalized:
            raise HTTPException(status_code=400, detail="canonical_name produces empty normalized name")
        existing = await session.scalar(
            select(DealBrand).where(
                DealBrand.normalized_name == normalized,
                DealBrand.id != brand.id,
            )
        )
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail=f"Another brand already uses normalized name '{normalized}'",
            )
        brand.normalized_name = normalized[:500]

    if "aliases" in values:
        brand.aliases = _clean_aliases(values.get("aliases"))

    if "default_outlet_search_query" in values:
        raw = values.get("default_outlet_search_query")
        if isinstance(raw, str):
            raw = " ".join(raw.split()).strip() or None
        brand.default_outlet_search_query = raw[:1000] if raw else None

    await session.commit()
    await session.refresh(brand)
    return await get_admin_brand(str(brand.id), session)


@router.delete("/{brand_id}", dependencies=[Depends(get_current_admin_user)])
async def delete_admin_brand(
    brand_id: str,
    session: AsyncSession = Depends(get_db_session),
):
    brand_uuid = _brand_uuid(brand_id)
    brand = await session.get(DealBrand, brand_uuid)
    if brand is None:
        raise HTTPException(status_code=404, detail="Brand not found")
    await session.delete(brand)
    await session.commit()
    return {"deleted": True, "id": str(brand_uuid)}
