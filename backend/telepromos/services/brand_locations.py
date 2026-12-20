from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from geoalchemy2 import WKTElement
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commons.geocoder import _is_suspicious_centroid, geocode_location, is_in_singapore, resolve_place, search_places_sg
from commons.logger import logger
from telepromos.models import DealBrand, DealBrandLocation, DealLocation

BRAND_LOCATION_TTL_DAYS = 90


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _norm(value: str | None) -> str:
    return " ".join((value or "").casefold().split()).strip()


def is_brand_locations_fresh(brand: DealBrand, *, has_locations: bool) -> bool:
    if not has_locations or brand.locations_fetched_at is None:
        return False
    fetched_at = brand.locations_fetched_at
    if fetched_at.tzinfo is None:
        fetched_at = fetched_at.replace(tzinfo=timezone.utc)
    return fetched_at >= (_now() - timedelta(days=BRAND_LOCATION_TTL_DAYS))


def _is_generic_sg_location(address: str | None) -> bool:
    if not address:
        return False
    value = address.strip().lower().rstrip(".")
    if value in {"singapore", "sg", "singapore, singapore"}:
        return True
    generic_markers = (
        "islandwide",
        "island wide",
        "multiple locations",
        "various locations",
        "nationwide",
        "all participating",
    )
    if any(marker in value for marker in generic_markers):
        return True
    if "all " in value and any(token in value for token in ("outlet", "store", "location", "branch")):
        return True
    return False


def build_geom(lat: float | None, lng: float | None):
    if lat is None or lng is None:
        return None
    return WKTElement(f"POINT({lng} {lat})", srid=4326)


def _same_outlet(row: DealBrandLocation, outlet: dict) -> bool:
    if outlet.get("place_id") and row.place_id:
        return str(row.place_id) == str(outlet["place_id"])
    return _norm(row.address) == _norm(outlet.get("address")) and _norm(row.venue_name) == _norm(outlet.get("venue_name"))


async def load_brand_locations(session: AsyncSession, brand_id) -> list[DealBrandLocation]:
    result = await session.execute(
        select(DealBrandLocation)
        .where(DealBrandLocation.brand_id == brand_id, DealBrandLocation.is_active.is_(True))
        .order_by(DealBrandLocation.created_at.asc(), DealBrandLocation.id.asc())
    )
    return list(result.scalars().all())


async def upsert_brand_locations(
    session: AsyncSession,
    *,
    brand: DealBrand,
    outlets: list[dict[str, Any]],
    source: str,
    deactivate_missing: bool,
) -> list[DealBrandLocation]:
    existing = (
        await session.execute(select(DealBrandLocation).where(DealBrandLocation.brand_id == brand.id))
    ).scalars().all()
    existing = list(existing)
    by_place_id = {str(r.place_id): r for r in existing if r.place_id}
    matched_ids: set = set()
    now = _now()

    for outlet in outlets:
        place_id = str(outlet["place_id"]) if outlet.get("place_id") else None
        row = by_place_id.get(place_id) if place_id else None
        if row is None:
            row = next((r for r in existing if r.id not in matched_ids and _same_outlet(r, outlet)), None)
        if row is None:
            row = DealBrandLocation(brand_id=brand.id)
            session.add(row)
            existing.append(row)
        row.venue_name = (outlet.get("venue_name") or brand.canonical_name or "")[:500] or None
        row.address = outlet.get("address")
        row.place_id = place_id
        row.geom = build_geom(outlet.get("lat"), outlet.get("lng"))
        row.is_active = True
        row.source = outlet.get("source") or source
        row.last_seen_at = now
        matched_ids.add(row.id)
        if place_id:
            by_place_id[place_id] = row

    if deactivate_missing:
        for row in existing:
            if row.id not in matched_ids:
                row.is_active = False

    brand.locations_fetched_at = now
    brand.locations_source = source
    await session.flush()
    return [r for r in existing if r.is_active]


async def _geocode_explicit_location(venue_name: str, loc: dict) -> dict | None:
    loc_venue = (loc.get("venue_name") or venue_name or "").strip() or venue_name
    loc_address = (loc.get("address") or "").strip() or None
    lat = loc.get("lat")
    lng = loc.get("lng")
    place_id = loc.get("place_id")
    if lat is None or lng is None or not loc_address:
        geolat, geolng, geocoded_address = await geocode_location(f"{loc_venue}, {loc_address or 'Singapore'}")
        if lat is None or lng is None:
            if _is_suspicious_centroid(geolat, geolng):
                return None
            lat, lng = geolat, geolng
        if not loc_address:
            loc_address = geocoded_address
    if lat is None or lng is None:
        return None
    if _is_generic_sg_location(loc_address) and _is_suspicious_centroid(float(lat), float(lng)):
        return None
    outlet = {
        "venue_name": loc_venue,
        "address": loc_address,
        "lat": float(lat),
        "lng": float(lng),
        "place_id": place_id,
        "source": "explicit",
    }
    if not is_in_singapore(outlet["lat"], outlet["lng"]):
        return None
    return outlet


async def _resolve_fallback_outlet(venue_name: str, deal_data: dict, post_lat, post_lng) -> dict | None:
    lat, lng = post_lat, post_lng
    address = deal_data.get("address")
    place = None
    if lat is None or lng is None or not address:
        place = await resolve_place(f"{venue_name}, Singapore")
        if place:
            if lat is None or lng is None:
                lat, lng = place.get("lat"), place.get("lng")
            if not address:
                address = place.get("address")
    if lat is None or lng is None:
        return None
    if _is_generic_sg_location(address) and _is_suspicious_centroid(float(lat), float(lng)):
        return None
    outlet = {
        "venue_name": venue_name,
        "address": address,
        "lat": float(lat),
        "lng": float(lng),
        "place_id": (place or {}).get("place_id"),
        "source": "post" if post_lat is not None and post_lng is not None else "google_places",
    }
    if not is_in_singapore(outlet["lat"], outlet["lng"]):
        return None
    return outlet


async def _discover_brand_outlets(
    *,
    brand: DealBrand,
    deal_data: dict,
    venue_name: str,
    post_lat,
    post_lng,
) -> tuple[list[dict[str, Any]], str, bool]:
    """Return (outlets, source, allow_locationless). Attempts full brand discovery."""
    explicit = [loc for loc in (deal_data.get("locations") or []) if isinstance(loc, dict) and (loc.get("venue_name") or loc.get("address"))]
    is_all_outlets = bool(deal_data.get("applies_to_all_outlets"))
    generic_address = _is_generic_sg_location(deal_data.get("address"))

    # Full brand discovery: always try to seed all known brand outlets (TTL controls frequency).
    # Explicit-partial deals still discover full brand locations, but deal_locations will only
    # materialize the deal's effective subset.
    brand_query = (
        deal_data.get("outlet_search_query")
        or brand.default_outlet_search_query
        or brand.canonical_name
        or venue_name
        or ""
    ).strip()
    if brand_query:
        query = brand_query if "singapore" in brand_query.lower() else f"{brand_query} Singapore"
        try:
            places = await search_places_sg(query, max_results=200)
        except Exception as e:
            logger.warning("Brand place search failed for '{}': {}", query, e)
            places = []
        if places:
            outlets = []
            for place in places:
                outlet = {
                    "venue_name": place.get("name") or brand.canonical_name or venue_name,
                    "address": place.get("address"),
                    "lat": place.get("lat"),
                    "lng": place.get("lng"),
                    "place_id": place.get("place_id"),
                    "source": "google_places",
                }
                if is_in_singapore(outlet.get("lat"), outlet.get("lng")):
                    outlets.append(outlet)
            if outlets:
                if not brand.default_outlet_search_query and deal_data.get("outlet_search_query"):
                    brand.default_outlet_search_query = str(deal_data.get("outlet_search_query"))[:500]
                return outlets, "google_places", False
        if is_all_outlets:
            logger.warning("All-outlets deal for '{}' but place search returned no results", venue_name)

    # Explicit locations (seed what we know).
    if explicit:
        outlets = []
        for loc in explicit:
            try:
                outlet = await _geocode_explicit_location(venue_name, loc)
            except Exception as e:
                logger.warning("Failed to geocode explicit location for '{}': {}", venue_name, e)
                continue
            if outlet:
                outlets.append(outlet)
        if outlets:
            return outlets, "explicit", False

    # Fallback single location.
    outlet = await _resolve_fallback_outlet(venue_name, deal_data, post_lat, post_lng)
    if outlet:
        return [outlet], outlet.get("source") or "post", False

    allow_locationless = bool(is_all_outlets or generic_address)
    return [], "none", allow_locationless


async def get_or_refresh_brand_locations(
    session: AsyncSession,
    *,
    brand: DealBrand,
    deal_data: dict,
    venue_name: str,
    post_lat,
    post_lng,
    force_refresh: bool = False,
) -> tuple[list[DealBrandLocation], bool]:
    existing = await load_brand_locations(session, brand.id)
    fresh = is_brand_locations_fresh(brand, has_locations=bool(existing))
    is_all_outlets = bool(deal_data.get("applies_to_all_outlets"))
    generic_address = _is_generic_sg_location(deal_data.get("address"))
    wants_full_brand_refresh = is_all_outlets or generic_address or not [loc for loc in (deal_data.get("locations") or []) if isinstance(loc, dict) and (loc.get("venue_name") or loc.get("address"))]
    cache_is_partial = (brand.locations_source in {None, "", "explicit", "post", "none"})

    # If cache is fresh but only partial (seeded from explicit/post), allow full refresh when this deal needs brand-wide coverage.
    if fresh and not force_refresh and not (cache_is_partial and wants_full_brand_refresh):
        logger.info("Using cached brand locations for '{}' ({} outlets)", brand.canonical_name, len(existing))
        # Additive seed: if deal has explicit locations not in cache, geocode and add them.
        explicit = [loc for loc in (deal_data.get("locations") or []) if isinstance(loc, dict) and (loc.get("venue_name") or loc.get("address"))]
        if explicit:
            new_outlets = []
            for loc in explicit:
                try:
                    outlet = await _geocode_explicit_location(venue_name, loc)
                except Exception as e:
                    logger.warning("Failed to geocode explicit location for '{}' during cache seed: {}", venue_name, e)
                    continue
                if outlet and not any(_same_outlet(row, outlet) for row in existing):
                    new_outlets.append(outlet)
            if new_outlets:
                await upsert_brand_locations(session, brand=brand, outlets=new_outlets, source=brand.locations_source or "explicit", deactivate_missing=False)
                existing = await load_brand_locations(session, brand.id)
        return existing, False

    outlets, source, allow_locationless = await _discover_brand_outlets(
        brand=brand, deal_data=deal_data, venue_name=venue_name, post_lat=post_lat, post_lng=post_lng,
    )
    if outlets:
        deactivate_missing = source == "google_places"
        existing = await upsert_brand_locations(
            session, brand=brand, outlets=outlets, source=source, deactivate_missing=deactivate_missing,
        )
        # If we did a full brand search but deal also had explicit locations not returned, seed them additively.
        explicit = [loc for loc in (deal_data.get("locations") or []) if isinstance(loc, dict) and (loc.get("venue_name") or loc.get("address"))]
        if explicit and source == "google_places":
            extra = []
            for loc in explicit:
                outlet = await _geocode_explicit_location(venue_name, loc)
                if outlet and not any(_same_outlet(row, outlet) for row in existing):
                    extra.append(outlet)
            if extra:
                await upsert_brand_locations(session, brand=brand, outlets=extra, source="explicit", deactivate_missing=False)
                existing = await load_brand_locations(session, brand.id)
        return existing, allow_locationless

    if existing:
        logger.warning("Brand location refresh returned no outlets for '{}'; using stale cache", brand.canonical_name)
        return existing, allow_locationless

    brand.locations_fetched_at = _now()
    brand.locations_source = "none"
    await session.flush()
    return [], allow_locationless


def _matches_location_hint(outlet: DealBrandLocation, hint: dict) -> bool:
    hint_place = hint.get("place_id")
    if hint_place and outlet.place_id and str(hint_place) == str(outlet.place_id):
        return True
    h_addr = _norm(hint.get("address"))
    h_name = _norm(hint.get("venue_name"))
    o_addr = _norm(outlet.address)
    o_name = _norm(outlet.venue_name)
    if h_addr and o_addr and (h_addr == o_addr or h_addr in o_addr or o_addr in h_addr):
        if not h_name or not o_name or h_name == o_name or h_name in o_name or o_name in h_name:
            return True
        # same address but different venue name - still likely same outlet
        return True
    if h_name and o_name and (h_name == o_name or h_name in o_name or o_name in h_name):
        # name-only match is weak; accept only when one side lacks address
        if not h_addr or not o_addr:
            return True
    return False


def select_effective_brand_locations(
    brand_locations: list[DealBrandLocation],
    deal_data: dict,
) -> list[DealBrandLocation]:
    if not brand_locations:
        return []

    excluded = [loc for loc in (deal_data.get("excluded_locations") or []) if isinstance(loc, dict)]
    included = [loc for loc in (deal_data.get("locations") or []) if isinstance(loc, dict)]
    applies_all = bool(deal_data.get("applies_to_all_outlets"))

    selected = list(brand_locations)

    if included and not applies_all:
        matched = [row for row in brand_locations if any(_matches_location_hint(row, hint) for hint in included)]
        if matched:
            selected = matched
        else:
            logger.warning("No brand cache locations matched explicit deal locations; falling back to all cached brand locations")
            selected = list(brand_locations)

    if excluded:
        selected = [row for row in selected if not any(_matches_location_hint(row, hint) for hint in excluded)]

    return selected


def materialize_deal_locations(deal_id, brand_locations: list[DealBrandLocation]) -> list[DealLocation]:
    rows: list[DealLocation] = []
    for loc in brand_locations:
        rows.append(
            DealLocation(
                deal_id=deal_id,
                brand_location_id=loc.id,
                venue_name=loc.venue_name,
                address=loc.address,
                place_id=loc.place_id,
                geom=loc.geom,
            )
        )
    return rows
