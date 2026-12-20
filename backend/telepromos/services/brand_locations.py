from __future__ import annotations

from dataclasses import dataclass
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


def _location_key(place_id: str | None, address: str | None, venue_name: str | None) -> tuple[str, str, str]:
    if place_id:
        return ("place_id", place_id.strip(), "")
    return ("addr_name", _norm(address), _norm(venue_name))


async def _resolve_excluded_place_ids(deal_data: dict, venue_name: str) -> set[str]:
    excluded = [
        loc
        for loc in (deal_data.get("excluded_locations") or [])
        if isinstance(loc, dict) and (loc.get("venue_name") or loc.get("address"))
    ]
    ids: set[str] = set()
    for loc in excluded:
        name = (loc.get("venue_name") or venue_name or "").strip() or venue_name
        address = (loc.get("address") or "").strip()
        query = f"{name}, {address or 'Singapore'}".strip()
        try:
            place = await resolve_place(query)
        except Exception as e:
            logger.warning("Failed resolving excluded place '{}' for '{}': {}", query, venue_name, e)
            continue
        place_id = place.get("place_id") if place else None
        if place_id:
            ids.add(str(place_id))
    if ids:
        logger.info("Resolved {} excluded outlet place_id(s) for '{}'", len(ids), venue_name)
    return ids


def _outlet_is_excluded(outlet: dict, excluded_place_ids: set[str], excluded_names: set[str]) -> bool:
    place_id = outlet.get("place_id")
    if place_id and str(place_id) in excluded_place_ids:
        return True
    name = _norm(outlet.get("venue_name"))
    address = _norm(outlet.get("address"))
    for ex in excluded_names:
        if not ex:
            continue
        if ex == name or ex == address:
            return True
        if ex and (ex in name or ex in address or name in ex or address in ex):
            return True
    return False


async def resolve_outlets_for_deal_data(
    deal_data: dict,
    *,
    venue_name: str,
    post_lat,
    post_lng,
) -> tuple[list[dict[str, Any]], bool]:
    """Resolve outlets from deal data. Returns (outlets, allow_locationless).

    Outlets are dicts with venue_name/address/lat/lng/place_id/source.
    """
    excluded_place_ids = await _resolve_excluded_place_ids(deal_data, venue_name)
    excluded_names = {
        _norm((loc or {}).get("venue_name") or (loc or {}).get("address"))
        for loc in (deal_data.get("excluded_locations") or [])
        if isinstance(loc, dict)
    }
    excluded_names.discard("")

    explicit = [
        loc for loc in (deal_data.get("locations") or [])
        if isinstance(loc, dict) and (loc.get("venue_name") or loc.get("address"))
    ]
    if explicit:
        outlets: list[dict[str, Any]] = []
        for loc in explicit:
            loc_venue = (loc.get("venue_name") or venue_name or "").strip() or venue_name
            loc_address = (loc.get("address") or "").strip() or None
            lat = loc.get("lat")
            lng = loc.get("lng")
            place_id = loc.get("place_id")
            if lat is None or lng is None or not loc_address:
                geolat, geolng, geocoded_address = await geocode_location(
                    f"{loc_venue}, {loc_address or 'Singapore'}"
                )
                if lat is None or lng is None:
                    if _is_suspicious_centroid(geolat, geolng):
                        continue
                    lat, lng = geolat, geolng
                if not loc_address:
                    loc_address = geocoded_address
            if lat is None or lng is None:
                continue
            if _is_generic_sg_location(loc_address) and _is_suspicious_centroid(float(lat), float(lng)):
                continue
            outlet = {
                "venue_name": loc_venue,
                "address": loc_address,
                "lat": float(lat),
                "lng": float(lng),
                "place_id": place_id,
                "source": "explicit",
            }
            if not is_in_singapore(outlet["lat"], outlet["lng"]):
                logger.info("Skipping non-SG outlet for '{}': {}", venue_name, loc_address)
                continue
            if not _outlet_is_excluded(outlet, excluded_place_ids, excluded_names):
                outlets.append(outlet)
        return outlets, False

    is_all_outlets = bool(deal_data.get("applies_to_all_outlets"))
    generic_address = _is_generic_sg_location(deal_data.get("address"))
    if is_all_outlets or generic_address:
        query = (deal_data.get("outlet_search_query") or venue_name or "").strip()
        if query:
            places = await search_places_sg(f"{query} Singapore", max_results=200)
            if places:
                outlets = []
                for place in places:
                    outlet = {
                        "venue_name": place.get("name") or venue_name,
                        "address": place.get("address"),
                        "lat": place.get("lat"),
                        "lng": place.get("lng"),
                        "place_id": place.get("place_id"),
                        "source": "google_places",
                    }
                    if not is_in_singapore(outlet.get("lat"), outlet.get("lng")):
                        continue
                    if not _outlet_is_excluded(outlet, excluded_place_ids, excluded_names):
                        outlets.append(outlet)
                return outlets, False
        if is_all_outlets:
            logger.warning(
                "All-outlets deal for '{}' but place search returned no results; skipping locations (deal will be saved without outlets)",
                venue_name,
            )
            return [], True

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
        return ([], True) if excluded_place_ids or is_all_outlets else ([], False)
    if _is_generic_sg_location(address) and _is_suspicious_centroid(float(lat), float(lng)):
        logger.warning("Skipping generic centroid location for '{}' (address='{}')", venue_name, address)
        return ([], True) if excluded_place_ids or is_all_outlets else ([], False)
    outlet = {
        "venue_name": venue_name,
        "address": address,
        "lat": float(lat),
        "lng": float(lng),
        "place_id": (place or {}).get("place_id"),
        "source": "post" if post_lat is not None and post_lng is not None else "google_places",
    }
    if not is_in_singapore(outlet["lat"], outlet["lng"]):
        logger.info("Skipping non-SG fallback location for '{}': {}", venue_name, address)
        return ([], True) if excluded_place_ids or is_all_outlets else ([], False)
    if _outlet_is_excluded(outlet, excluded_place_ids, excluded_names):
        return [], True
    return [outlet], False


async def load_brand_locations(session: AsyncSession, brand_id) -> list[DealBrandLocation]:
    result = await session.execute(
        select(DealBrandLocation)
        .where(DealBrandLocation.brand_id == brand_id, DealBrandLocation.is_active.is_(True))
        .order_by(DealBrandLocation.created_at.asc())
    )
    return list(result.scalars().all())


def _same_outlet(row: DealBrandLocation, outlet: dict) -> bool:
    if outlet.get("place_id") and row.place_id:
        return str(row.place_id) == str(outlet["place_id"])
    return _norm(row.address) == _norm(outlet.get("address")) and _norm(row.venue_name) == _norm(outlet.get("venue_name"))


async def upsert_brand_locations(
    session: AsyncSession,
    *,
    brand: DealBrand,
    outlets: list[dict[str, Any]],
    source: str,
) -> list[DealBrandLocation]:
    existing = await load_brand_locations(session, brand.id)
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
        row.source = source
        row.last_seen_at = now
        matched_ids.add(row.id)
        if place_id:
            by_place_id[place_id] = row

    # For authoritative full refreshes (all outlets), deactivate unseen rows.
    if source == "google_places":
        for row in existing:
            if row.id not in matched_ids:
                row.is_active = False

    brand.locations_fetched_at = now
    brand.locations_source = source
    await session.flush()
    return [r for r in existing if r.is_active]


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

    if fresh and not force_refresh:
        logger.info("Using cached brand locations for '{}' ({} outlets)", brand.canonical_name, len(existing))
        # Seed any explicit locations from this deal into cache (additive) without API search.
        explicit = [
            loc for loc in (deal_data.get("locations") or [])
            if isinstance(loc, dict) and (loc.get("venue_name") or loc.get("address"))
        ]
        if explicit and not bool(deal_data.get("applies_to_all_outlets")):
            outlets, _ = await resolve_outlets_for_deal_data(
                {"locations": explicit, "excluded_locations": [], "applies_to_all_outlets": False, "address": deal_data.get("address")},
                venue_name=venue_name,
                post_lat=post_lat,
                post_lng=post_lng,
            )
            if outlets:
                existing = await upsert_brand_locations(session, brand=brand, outlets=outlets, source="explicit")
        return existing, False

    # Refresh: for all-outlets or generic deals, resolve full brand list.
    refresh_data = dict(deal_data)
    # If explicit-only deal, still try to discover all outlets for the brand cache when we have a query/venue.
    if not refresh_data.get("applies_to_all_outlets") and not _is_generic_sg_location(refresh_data.get("address")):
        explicit = [loc for loc in (refresh_data.get("locations") or []) if isinstance(loc, dict) and (loc.get("venue_name") or loc.get("address"))]
        if explicit:
            # Seed explicit outlets into cache, but don't replace full cache unless we do all-outlet search.
            outlets, allow_locationless = await resolve_outlets_for_deal_data(refresh_data, venue_name=venue_name, post_lat=post_lat, post_lng=post_lng)
            if outlets:
                source = "google_places" if refresh_data.get("applies_to_all_outlets") else "explicit"
                existing = await upsert_brand_locations(session, brand=brand, outlets=outlets, source=source)
                if source == "explicit":
                    brand.locations_fetched_at = brand.locations_fetched_at or _now()
                    await session.flush()
            # If cache now has something, return it. If this is a first explicit-only deal, we keep it.
            existing = await load_brand_locations(session, brand.id)
            return existing, allow_locationless

    outlets, allow_locationless = await resolve_outlets_for_deal_data(refresh_data, venue_name=venue_name, post_lat=post_lat, post_lng=post_lng)
    if outlets:
        source = "google_places" if (refresh_data.get("applies_to_all_outlets") or _is_generic_sg_location(refresh_data.get("address"))) else ("explicit" if (refresh_data.get("locations") or []) else "google_places")
        existing = await upsert_brand_locations(session, brand=brand, outlets=outlets, source=source)
    elif existing:
        logger.warning("Brand location refresh returned no outlets for '{}'; using stale cache", brand.canonical_name)
        return existing, allow_locationless
    else:
        # no cache and no outlets
        brand.locations_fetched_at = _now()
        brand.locations_source = "none"
        await session.flush()
        return [], allow_locationless

    existing = await load_brand_locations(session, brand.id)
    return existing, allow_locationless


def _matches_location_hint(outlet: DealBrandLocation, hint: dict) -> bool:
    hint_place = hint.get("place_id")
    if hint_place and outlet.place_id and str(hint_place) == str(outlet.place_id):
        return True
    h_addr = _norm(hint.get("address"))
    h_name = _norm(hint.get("venue_name"))
    o_addr = _norm(outlet.address)
    o_name = _norm(outlet.venue_name)
    if h_addr and o_addr and (h_addr == o_addr or h_addr in o_addr or o_addr in h_addr):
        return True
    if h_name and o_name and (h_name == o_name or h_name in o_name or o_name in h_name):
        # Avoid matching generic brand name alone unless address also aligns.
        if h_addr or o_addr:
            return h_addr == o_addr or not h_addr or not o_addr
        return True
    return False


def select_effective_brand_locations(
    brand_locations: list[DealBrandLocation],
    deal_data: dict,
) -> list[DealBrandLocation]:
    """Pick deal-effective locations from brand cache based on deal T&C."""
    if not brand_locations:
        return []

    excluded = [loc for loc in (deal_data.get("excluded_locations") or []) if isinstance(loc, dict)]
    included = [loc for loc in (deal_data.get("locations") or []) if isinstance(loc, dict)]
    applies_all = bool(deal_data.get("applies_to_all_outlets"))
    generic = _is_generic_sg_location(deal_data.get("address"))

    selected = list(brand_locations)

    # Explicit location list means deal applies only there (unless it's all-outlets signal).
    if included and not applies_all:
        selected = [row for row in brand_locations if any(_matches_location_hint(row, hint) for hint in included)]
        # If we couldn't map any hints to cache (e.g. stale cache missing them), fall back to all cached
        # locations rather than dropping the deal; materialization will still produce rows if cache exists.
        if not selected:
            logger.warning("No brand cache locations matched explicit deal locations; falling back to brand cache")
            selected = list(brand_locations)

    if excluded:
        selected = [row for row in selected if not any(_matches_location_hint(row, hint) for hint in excluded)]

    # Generic/all-outlets with no explicit include means all cached locations.
    _ = generic
    return selected


def materialize_deal_locations(
    deal_id,
    brand_locations: list[DealBrandLocation],
) -> list[DealLocation]:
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
