from datetime import datetime, timezone

from geoalchemy2 import WKTElement
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commons import settings
from commons.geocoder import _is_suspicious_centroid, geocode_location, is_in_singapore, resolve_place, search_places_sg
from commons.instagram import get_instagram_client
from commons.logger import logger
from telepromos.models import Deal, DealLocation, DealPost, DealSource

from .deals_extractor import extract_deal_from_caption


async def sync_deal_sources_from_config(session: AsyncSession) -> None:
    raw = settings.instagram_deal_creators
    configured_usernames = {u.strip().lower() for u in raw.split(",") if u.strip()}

    result = await session.execute(select(DealSource))
    all_sources = result.scalars().all()

    existing_usernames = {s.username: s for s in all_sources}

    for username in configured_usernames:
        if username in existing_usernames:
            source = existing_usernames[username]
            source.media_source = "instagram"
            if not source.is_active:
                source.is_active = True
                logger.info("Re-activated deal source: {}", username)
        else:
            source = DealSource(
                username=username, media_source="instagram", is_active=True
            )
            session.add(source)
            logger.info("Added deal source from config: {}", username)

    for username, source in existing_usernames.items():
        if username not in configured_usernames and source.is_active:
            source.is_active = False
            logger.info("De-activated deal source (removed from config): {}", username)

    await session.commit()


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
    # "All outlets/stores/locations/branches ..." (possibly with brand words between)
    if "all " in value and any(
        token in value for token in ("outlet", "store", "location", "branch")
    ):
        return True
    return False


def _build_geom(lat: float | None, lng: float | None):
    if lat is None or lng is None:
        return None
    return WKTElement(f"POINT({lng} {lat})", srid=4326)


def _make_deal(*, title: str, venue_name: str, deal_data: dict, address: str | None, lat, lng, source_post_id):
    return Deal(
        title=title[:500],
        description=deal_data.get("description"),
        venue_name=venue_name[:500],
        category=deal_data.get("category") or "others",
        discount_text=deal_data.get("discount_text"),
        pct_off=deal_data.get("pct_off"),
        valid_from=deal_data.get("valid_from"),
        valid_until=deal_data.get("valid_until"),
        terms=deal_data.get("terms"),
        source_post_id=source_post_id,
    )


def _location_rows(deal: Deal, outlets: list[dict]) -> list[DealLocation]:
    rows: list[DealLocation] = []
    for outlet in outlets:
        lat = outlet.get("lat")
        lng = outlet.get("lng")
        rows.append(
            DealLocation(
                deal_id=deal.id,
                venue_name=(outlet.get("venue_name") or deal.venue_name)[:500],
                address=outlet.get("address"),
                place_id=outlet.get("place_id"),
                geom=_build_geom(lat, lng),
            )
        )
    return rows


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
        place = await resolve_place(query)
        place_id = place.get("place_id") if place else None
        if place_id:
            ids.add(str(place_id))
    if ids:
        logger.info("Resolved {} excluded outlet place_id(s) for '{}'", len(ids), venue_name)
    return ids


def _outlet_is_excluded(outlet: dict, excluded_place_ids: set[str]) -> bool:
    place_id = outlet.get("place_id")
    return bool(place_id and str(place_id) in excluded_place_ids)


async def _create_deals_for_post(
    session: AsyncSession,
    *,
    db_post: DealPost,
    deal_data: dict,
    venue_name: str,
    title: str,
    post_lat,
    post_lng,
) -> list[Deal]:
    outlets, allow_locationless = await _resolve_outlet_locations(
        deal_data,
        venue_name=venue_name,
        post_lat=post_lat,
        post_lng=post_lng,
    )
    if not outlets and not allow_locationless:
        return []

    primary = outlets[0] if outlets else {}
    deal = _make_deal(
        title=title,
        venue_name=primary.get("venue_name") or venue_name,
        deal_data=deal_data,
        address=primary.get("address") or deal_data.get("address"),
        lat=primary.get("lat"),
        lng=primary.get("lng"),
        source_post_id=db_post.id,
    )
    session.add(deal)
    await session.flush()
    for loc in _location_rows(deal, outlets):
        session.add(loc)
    return [deal]


async def reingest_deal_post(post: DealPost, session: AsyncSession) -> list[Deal]:
    """Re-fetch and re-extract a single Instagram post, replacing its deal data/locations.

    Preserves the canonical Deal row (and its ID/bookmarks) when one exists.
    """
    source = post.source
    if source is None:
        source = await session.get(DealSource, post.source_id)
    if source is None:
        raise ValueError("Deal source not found for post")
    if source.media_source != "instagram":
        raise ValueError(f"Unsupported media source: {source.media_source}")

    client = await get_instagram_client()
    data = await client.fetch_post(post.shortcode)

    post.caption = data.get("caption")
    post.raw_json = data.get("raw_json")
    post.taken_at = data.get("taken_at")

    # Refresh source timestamp so manual reingest is visible in admin.
    source.last_checked_at = datetime.now(timezone.utc)

    deal_data = {}
    if data.get("caption"):
        deal_data = await extract_deal_from_caption(data["caption"])

    venue_name = deal_data.get("venue_name") or data.get("location_name")
    if not venue_name:
        logger.warning("No venue extracted for reingested post {}, no deals created", post.shortcode)
        return []

    title = (deal_data.get("title") or venue_name)[:500]
    outlets, allow_locationless = await _resolve_outlet_locations(
        deal_data,
        venue_name=venue_name,
        post_lat=data.get("lat"),
        post_lng=data.get("lng"),
    )
    if not outlets and not allow_locationless:
        logger.warning("No resolvable location for reingested post {}, no deals created", post.shortcode)
        return []

    existing_deals = (
        await session.execute(
            select(Deal).where(Deal.source_post_id == post.id).order_by(Deal.created_at.asc())
        )
    ).scalars().all()

    primary = outlets[0] if outlets else {}
    if existing_deals:
        deal = existing_deals[0]
        deal.title = title[:500]
        deal.description = deal_data.get("description")
        deal.venue_name = (primary.get("venue_name") or venue_name)[:500]
        deal.category = deal_data.get("category") or "others"
        # address stored on deal_locations
        # geom stored on deal_locations (Deal.geom removed)
        deal.discount_text = deal_data.get("discount_text")
        deal.pct_off = deal_data.get("pct_off")
        deal.valid_from = deal_data.get("valid_from")
        deal.valid_until = deal_data.get("valid_until")
        deal.terms = deal_data.get("terms")
        # remove duplicate deal rows from old multi-deal model; keep canonical first
        for extra in existing_deals[1:]:
            await session.delete(extra)
        # replace locations only when we have a resolved set; avoid wiping good data
        if outlets:
            existing_locs = (
                await session.execute(select(DealLocation).where(DealLocation.deal_id == deal.id))
            ).scalars().all()
            for loc in existing_locs:
                await session.delete(loc)
            await session.flush()
            for loc in _location_rows(deal, outlets):
                session.add(loc)
        elif not allow_locationless:
            existing_locs = (
                await session.execute(select(DealLocation).where(DealLocation.deal_id == deal.id))
            ).scalars().all()
            for loc in existing_locs:
                await session.delete(loc)
        return [deal]

    # No existing deal (legacy edge case): create one.
    deal = _make_deal(
        title=title,
        venue_name=primary.get("venue_name") or venue_name,
        deal_data=deal_data,
        address=primary.get("address") or deal_data.get("address"),
        lat=primary.get("lat"),
        lng=primary.get("lng"),
        source_post_id=post.id,
    )
    session.add(deal)
    await session.flush()
    for loc in _location_rows(deal, outlets):
        session.add(loc)
    return [deal]


async def _resolve_outlet_locations(deal_data: dict, venue_name: str, post_lat, post_lng):
    """Return (outlets, allow_locationless).

    Priority:
    1) explicit locations extracted by LLM (geocode each)
    2) all-outlets deal -> Places search
    3) fallback single location (post coords / geocode venue)
    """
    excluded_place_ids = await _resolve_excluded_place_ids(deal_data, venue_name)
    explicit = [
        loc for loc in (deal_data.get("locations") or [])
        if isinstance(loc, dict) and (loc.get("venue_name") or loc.get("address"))
    ]
    if explicit:
        outlets = []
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
            }
            if not is_in_singapore(outlet["lat"], outlet["lng"]):
                logger.info("Skipping non-SG outlet for '{}': {}", venue_name, loc_address)
                continue
            if not _outlet_is_excluded(outlet, excluded_place_ids):
                outlets.append(outlet)
        return outlets, False

    is_all_outlets = bool(deal_data.get("applies_to_all_outlets"))
    generic_address = _is_generic_sg_location(deal_data.get("address"))
    # Use Places search only for explicit all-outlets signals, or when the only
    # location is a generic "Singapore" address (common for islandwide promos).
    # Avoid guessing from coordinates alone.
    if is_all_outlets or generic_address:
        query = (deal_data.get("outlet_search_query") or venue_name or "").strip()
        if query:
            places = await search_places_sg(f"{query} Singapore", max_results=200)
            if places:
                outlets = [
                    {
                        "venue_name": place["name"] or venue_name,
                        "address": place.get("address"),
                        "lat": place.get("lat"),
                        "lng": place.get("lng"),
                        "place_id": place.get("place_id"),
                    }
                    for place in places
                    if is_in_singapore(place.get("lat"), place.get("lng"))
                ]
                outlets = [o for o in outlets if not _outlet_is_excluded(o, excluded_place_ids)]
                return outlets, False
        if is_all_outlets:
            logger.warning(
                "All-outlets deal for '{}' but place search returned no results; skipping locations (deal will be saved without outlets)",
                venue_name,
            )
            return [], True

    # Fallback: single location from post coords or geocode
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
    # Avoid storing the meaningless country-centroid for a generic address
    if _is_generic_sg_location(address) and _is_suspicious_centroid(float(lat), float(lng)):
        logger.warning(
            "Skipping generic centroid location for '{}' (address='{}')",
            venue_name,
            address,
        )
        return ([], True) if excluded_place_ids or is_all_outlets else ([], False)
    outlet = {
        "venue_name": venue_name,
        "address": address,
        "lat": float(lat),
        "lng": float(lng),
        "place_id": (place or {}).get("place_id"),
    }
    if not is_in_singapore(outlet["lat"], outlet["lng"]):
        logger.info("Skipping non-SG fallback location for '{}': {}", venue_name, address)
        return ([], True) if excluded_place_ids or is_all_outlets else ([], False)
    if _outlet_is_excluded(outlet, excluded_place_ids):
        return [], True
    return [outlet], False


async def ingest_source_posts(source: DealSource, session: AsyncSession, posts_limit: int = 10) -> list[Deal]:
    username = source.username
    logger.info("Starting deal ingestion for source: {}", username)

    client = await get_instagram_client()
    posts_data = await client.fetch_user_posts(username, posts_limit=posts_limit)

    new_deals: list[Deal] = []
    for data in posts_data:
        shortcode = data["shortcode"]

        existing = await session.execute(
            select(DealPost).where(DealPost.shortcode == shortcode)
        )
        if existing.scalar_one_or_none():
            logger.debug("Skipping existing deal post: {}", shortcode)
            continue

        db_post = DealPost(
            shortcode=shortcode,
            source_id=source.id,
            caption=data["caption"],
            raw_json=data["raw_json"],
            taken_at=data["taken_at"],
        )
        session.add(db_post)
        await session.flush()

        deal_data = {}
        if data["caption"]:
            deal_data = await extract_deal_from_caption(data["caption"])

        venue_name = deal_data.get("venue_name") or data.get("location_name")
        if not venue_name:
            logger.debug("No venue extracted for post {}, skipping deal", shortcode)
            continue

        title = (deal_data.get("title") or venue_name)[:500]
        created = await _create_deals_for_post(
            session,
            db_post=db_post,
            deal_data=deal_data,
            venue_name=venue_name,
            title=title,
            post_lat=data.get("lat"),
            post_lng=data.get("lng"),
        )
        if not created:
            logger.debug("No resolvable location for post {}, skipping deal", shortcode)
            continue
        new_deals.extend(created)
        logger.debug(
            "Ingested {} deal row(s) for post {} by {}: venue={}",
            len(created),
            shortcode,
            username,
            venue_name,
        )

    source.last_checked_at = datetime.now(timezone.utc)
    logger.info("Finished deal ingestion for {}: {} new deals", username, len(new_deals))
    return new_deals
