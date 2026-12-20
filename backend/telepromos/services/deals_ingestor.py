from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commons import settings
from commons.instagram import get_instagram_client
from commons.logger import logger
from telepromos.models import Deal, DealLocation, DealPost, DealSource

from .brand_locations import get_or_refresh_brand_locations, materialize_deal_locations, select_effective_brand_locations
from .brands import resolve_brand
from .deals_deduper import check_deal_duplicate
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
            source = DealSource(username=username, media_source="instagram", is_active=True)
            session.add(source)
            logger.info("Added deal source from config: {}", username)

    for username, source in existing_usernames.items():
        if username not in configured_usernames and source.is_active:
            source.is_active = False
            logger.info("De-activated deal source (removed from config): {}", username)

    await session.commit()


def _make_deal(*, title: str, venue_name: str, deal_data: dict, source_post_id, brand_id):
    return Deal(
        brand_id=brand_id,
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


async def _resolve_brand(
    session: AsyncSession,
    *,
    deal_data: dict,
    caption: str | None,
    venue_name: str,
):
    brand_resolution = await resolve_brand(
        session,
        extracted_brand_name=deal_data.get("brand_name"),
        venue_name=venue_name,
        caption=caption,
        outlet_search_query=deal_data.get("outlet_search_query"),
    )
    return brand_resolution.brand


async def _effective_brand_locations(
    session: AsyncSession,
    *,
    brand,
    deal_data: dict,
    venue_name: str,
    post_lat,
    post_lng,
):
    brand_locations, allow_locationless = await get_or_refresh_brand_locations(
        session,
        brand=brand,
        deal_data=deal_data,
        venue_name=venue_name,
        post_lat=post_lat,
        post_lng=post_lng,
    )
    return select_effective_brand_locations(brand_locations, deal_data), allow_locationless


async def _mark_post_duplicate(session: AsyncSession, post: DealPost, *, duplicate_of_deal_id, reason: str, confidence: str | None):
    post.ingest_status = "skipped_duplicate"
    post.duplicate_of_deal_id = duplicate_of_deal_id
    post.dedupe_reason = (reason or "")[:1000] or None
    post.dedupe_confidence = (confidence or "")[:16] or None


async def _create_deals_for_post(
    session: AsyncSession,
    *,
    db_post: DealPost,
    deal_data: dict,
    caption: str | None,
    venue_name: str,
    title: str,
    post_lat,
    post_lng,
) -> list[Deal]:
    brand = await _resolve_brand(
        session,
        deal_data=deal_data,
        caption=caption,
        venue_name=venue_name,
    )

    dedupe = await check_deal_duplicate(
        session,
        brand_id=brand.id,
        deal_data=deal_data,
        caption=caption,
    )
    if dedupe.duplicate:
        await _mark_post_duplicate(
            session,
            db_post,
            duplicate_of_deal_id=dedupe.matched_deal_id,
            reason=dedupe.reason,
            confidence=dedupe.confidence,
        )
        logger.info(
            "Skipping duplicate deal for post {} brand='{}' matched_deal_id={} reason={}",
            db_post.shortcode,
            brand.canonical_name,
            dedupe.matched_deal_id,
            dedupe.reason,
        )
        return []

    effective_locations, allow_locationless = await _effective_brand_locations(
        session,
        brand=brand,
        deal_data=deal_data,
        venue_name=venue_name,
        post_lat=post_lat,
        post_lng=post_lng,
    )
    if not effective_locations and not allow_locationless:
        return []

    primary = effective_locations[0] if effective_locations else None
    deal = _make_deal(
        title=title,
        venue_name=(primary.venue_name if primary and primary.venue_name else venue_name),
        deal_data=deal_data,
        source_post_id=db_post.id,
        brand_id=brand.id,
    )
    session.add(deal)
    await session.flush()
    for loc in materialize_deal_locations(deal.id, effective_locations):
        session.add(loc)
    db_post.ingest_status = "ingested"
    return [deal]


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
            ingest_status="pending",
        )
        session.add(db_post)
        await session.flush()

        deal_data = {}
        if data["caption"]:
            deal_data = await extract_deal_from_caption(data["caption"])

        venue_name = deal_data.get("venue_name") or data.get("location_name")
        if not venue_name:
            logger.debug("No venue extracted for post {}, skipping deal", shortcode)
            db_post.ingest_status = "no_deal"
            continue

        title = (deal_data.get("title") or venue_name)[:500]
        created = await _create_deals_for_post(
            session,
            db_post=db_post,
            deal_data=deal_data,
            caption=data.get("caption"),
            venue_name=venue_name,
            title=title,
            post_lat=data.get("lat"),
            post_lng=data.get("lng"),
        )
        if not created:
            if db_post.ingest_status != "skipped_duplicate":
                db_post.ingest_status = "no_location"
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
    post.ingest_status = "pending"
    post.duplicate_of_deal_id = None
    post.dedupe_reason = None
    post.dedupe_confidence = None

    source.last_checked_at = datetime.now(timezone.utc)

    deal_data = {}
    if data.get("caption"):
        deal_data = await extract_deal_from_caption(data["caption"])

    venue_name = deal_data.get("venue_name") or data.get("location_name")
    if not venue_name:
        logger.warning("No venue extracted for reingested post {}, no deals created", post.shortcode)
        post.ingest_status = "no_deal"
        return []

    title = (deal_data.get("title") or venue_name)[:500]
    brand = await _resolve_brand(
        session,
        deal_data=deal_data,
        caption=data.get("caption"),
        venue_name=venue_name,
    )

    existing_deals = (
        await session.execute(
            select(Deal).where(Deal.source_post_id == post.id).order_by(Deal.created_at.asc())
        )
    ).scalars().all()
    ignore_deal_id = existing_deals[0].id if existing_deals else None

    dedupe = await check_deal_duplicate(
        session,
        brand_id=brand.id,
        deal_data=deal_data,
        caption=data.get("caption"),
        ignore_deal_id=ignore_deal_id,
    )
    if dedupe.duplicate:
        await _mark_post_duplicate(
            session,
            post,
            duplicate_of_deal_id=dedupe.matched_deal_id,
            reason=dedupe.reason,
            confidence=dedupe.confidence,
        )
        for deal in existing_deals:
            await session.delete(deal)
        logger.info("Reingested post {} marked duplicate of {}", post.shortcode, dedupe.matched_deal_id)
        return []

    effective_locations, allow_locationless = await _effective_brand_locations(
        session,
        brand=brand,
        deal_data=deal_data,
        venue_name=venue_name,
        post_lat=data.get("lat"),
        post_lng=data.get("lng"),
    )
    if not effective_locations and not allow_locationless:
        logger.warning("No resolvable location for reingested post {}, no deals created", post.shortcode)
        post.ingest_status = "no_location"
        for deal in existing_deals:
            await session.delete(deal)
        return []

    primary = effective_locations[0] if effective_locations else None
    if existing_deals:
        deal = existing_deals[0]
        deal.brand_id = brand.id
        deal.title = title[:500]
        deal.description = deal_data.get("description")
        deal.venue_name = ((primary.venue_name if primary and primary.venue_name else None) or venue_name)[:500]
        deal.category = deal_data.get("category") or "others"
        deal.discount_text = deal_data.get("discount_text")
        deal.pct_off = deal_data.get("pct_off")
        deal.valid_from = deal_data.get("valid_from")
        deal.valid_until = deal_data.get("valid_until")
        deal.terms = deal_data.get("terms")
        for extra in existing_deals[1:]:
            await session.delete(extra)
        existing_locs = (
            await session.execute(select(DealLocation).where(DealLocation.deal_id == deal.id))
        ).scalars().all()
        for loc in existing_locs:
            await session.delete(loc)
        await session.flush()
        for loc in materialize_deal_locations(deal.id, effective_locations):
            session.add(loc)
        post.ingest_status = "ingested"
        return [deal]

    deal = _make_deal(
        title=title,
        venue_name=((primary.venue_name if primary and primary.venue_name else None) or venue_name),
        deal_data=deal_data,
        source_post_id=post.id,
        brand_id=brand.id,
    )
    session.add(deal)
    await session.flush()
    for loc in materialize_deal_locations(deal.id, effective_locations):
        session.add(loc)
    post.ingest_status = "ingested"
    return [deal]
