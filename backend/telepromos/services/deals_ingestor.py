from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commons import settings
from commons.instagram import get_instagram_client
from commons.logger import logger
from telepromos.helpers import (
    apply_deal_fields,
    reset_extraction_state,
    store_scraped_post_data,
    utc_now,
)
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
        source = existing_usernames.get(username)
        if source:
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


async def _replace_deal_locations(session: AsyncSession, deal: Deal, locations) -> None:
    existing_locs = (
        await session.execute(select(DealLocation).where(DealLocation.deal_id == deal.id))
    ).scalars().all()
    for loc in existing_locs:
        await session.delete(loc)
    await session.flush()
    for loc in materialize_deal_locations(deal.id, locations):
        session.add(loc)


async def _apply_extracted_post(
    session: AsyncSession,
    *,
    db_post: DealPost,
    deal_data: dict,
    caption: str | None,
    venue_name: str,
    title: str,
    post_lat,
    post_lng,
    existing_deals: list[Deal],
) -> list[Deal]:
    reset_extraction_state(db_post)

    brand = await _resolve_brand(
        session,
        deal_data=deal_data,
        caption=caption,
        venue_name=venue_name,
    )

    ignore_deal_id = existing_deals[0].id if existing_deals else None
    dedupe = await check_deal_duplicate(
        session,
        brand_id=brand.id,
        deal_data=deal_data,
        caption=caption,
        ignore_deal_id=ignore_deal_id,
    )
    if dedupe.duplicate:
        await _mark_post_duplicate(
            session,
            db_post,
            duplicate_of_deal_id=dedupe.matched_deal_id,
            reason=dedupe.reason,
            confidence=dedupe.confidence,
        )
        for deal in existing_deals:
            await session.delete(deal)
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
        db_post.ingest_status = "no_location"
        for deal in existing_deals:
            await session.delete(deal)
        return []

    primary = effective_locations[0] if effective_locations else None
    resolved_venue = (primary.venue_name if primary and primary.venue_name else None) or venue_name

    if existing_deals:
        deal = existing_deals[0]
        apply_deal_fields(
            deal,
            title=title,
            venue_name=resolved_venue,
            deal_data=deal_data,
            brand_id=brand.id,
        )
        for extra in existing_deals[1:]:
            await session.delete(extra)
        await _replace_deal_locations(session, deal, effective_locations)
        db_post.ingest_status = "ingested"
        return [deal]

    deal = Deal()
    apply_deal_fields(
        deal,
        title=title,
        venue_name=resolved_venue,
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
    return await _apply_extracted_post(
        session,
        db_post=db_post,
        deal_data=deal_data,
        caption=caption,
        venue_name=venue_name,
        title=title,
        post_lat=post_lat,
        post_lng=post_lng,
        existing_deals=[],
    )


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
        existing_post = existing.scalar_one_or_none()
        if existing_post:
            if existing_post.ingest_status != "pending":
                logger.debug("Skipping existing deal post: {}", shortcode)
                continue
            db_post = existing_post
            reset_extraction_state(db_post)
            store_scraped_post_data(db_post, data)
            logger.info("Retrying pending deal post: {}", shortcode)
        else:
            db_post = DealPost(
                shortcode=shortcode,
                source_id=source.id,
                ingest_status="pending",
            )
            store_scraped_post_data(db_post, data)
            session.add(db_post)

        # Release the DB connection before slow LLM extraction (Neon/poolers
        # can drop idle connections held open across multi-minute retries).
        await session.commit()

        try:
            deal_data = {}
            if db_post.caption:
                deal_data = await extract_deal_from_caption(db_post.caption)

            venue_name = deal_data.get("venue_name") or db_post.location_name
            if not venue_name:
                logger.debug("No venue extracted for post {}, skipping deal", shortcode)
                db_post.ingest_status = "no_deal"
                await session.commit()
                continue

            title = (deal_data.get("title") or venue_name)[:500]
            created = await _create_deals_for_post(
                session,
                db_post=db_post,
                deal_data=deal_data,
                caption=db_post.caption,
                venue_name=venue_name,
                title=title,
                post_lat=db_post.lat,
                post_lng=db_post.lng,
            )
            if not created:
                if db_post.ingest_status != "skipped_duplicate":
                    db_post.ingest_status = "no_location"
                    logger.debug("No resolvable location for post {}, skipping deal", shortcode)
                await session.commit()
                continue
            new_deals.extend(created)
            await session.commit()
            logger.debug(
                "Ingested {} deal row(s) for post {} by {}: venue={}",
                len(created),
                shortcode,
                username,
                venue_name,
            )
        except Exception:
            await session.rollback()
            # Leave the post as pending so it can be retried, without poisoning
            # the rest of the source run.
            try:
                db_post.ingest_status = "pending"
                await session.commit()
            except Exception:
                await session.rollback()
            raise

    source.last_checked_at = utc_now()
    await session.commit()
    logger.info("Finished deal ingestion for {}: {} new deals", username, len(new_deals))
    return new_deals


async def rescrape_deal_post(post: DealPost, session: AsyncSession) -> DealPost:
    source = post.source
    if source is None:
        source = await session.get(DealSource, post.source_id)
    if source is None:
        raise ValueError("Deal source not found for post")
    if source.media_source != "instagram":
        raise ValueError(f"Unsupported media source: {source.media_source}")

    client = await get_instagram_client()
    data = await client.fetch_post(post.shortcode)
    store_scraped_post_data(post, data)
    reset_extraction_state(post)
    source.last_checked_at = utc_now()
    logger.info("Re-scraped post {} from Instagram", post.shortcode)
    return post


async def reextract_deal_post(post: DealPost, session: AsyncSession) -> list[Deal]:
    caption = post.caption
    deal_data = {}
    if caption:
        deal_data = await extract_deal_from_caption(caption)

    venue_name = deal_data.get("venue_name") or post.location_name
    if not venue_name:
        reset_extraction_state(post)
        post.ingest_status = "no_deal"
        logger.warning("No venue extracted from stored post {}, no deals created", post.shortcode)
        return []

    title = (deal_data.get("title") or venue_name)[:500]
    existing_deals = (
        await session.execute(
            select(Deal).where(Deal.source_post_id == post.id).order_by(Deal.created_at.asc())
        )
    ).scalars().all()
    created = await _apply_extracted_post(
        session,
        db_post=post,
        deal_data=deal_data,
        caption=caption,
        venue_name=venue_name,
        title=title,
        post_lat=post.lat,
        post_lng=post.lng,
        existing_deals=list(existing_deals),
    )
    logger.info("Re-extracted post {} from stored data: {} deal row(s)", post.shortcode, len(created))
    return created


async def reingest_deal_post(post: DealPost, session: AsyncSession) -> list[Deal]:
    await rescrape_deal_post(post, session)
    return await reextract_deal_post(post, session)
