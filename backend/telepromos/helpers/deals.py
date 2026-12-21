from telepromos.models import Deal, DealPost


def store_scraped_post_data(post: DealPost, data: dict) -> None:
    post.caption = data.get("caption")
    post.raw_json = data.get("raw_json")
    post.taken_at = data.get("taken_at")
    post.location_name = data.get("location_name")
    post.lat = data.get("lat")
    post.lng = data.get("lng")


def reset_extraction_state(post: DealPost) -> None:
    post.ingest_status = "pending"
    post.duplicate_of_deal_id = None
    post.dedupe_reason = None
    post.dedupe_confidence = None


def apply_deal_fields(
    deal: Deal,
    *,
    title: str,
    venue_name: str,
    deal_data: dict,
    source_post_id=None,
    brand_id=None,
) -> None:
    if source_post_id is not None:
        deal.source_post_id = source_post_id
    if brand_id is not None:
        deal.brand_id = brand_id
    deal.title = title[:500]
    deal.description = deal_data.get("description")
    deal.venue_name = venue_name[:500]
    deal.category = deal_data.get("category") or "others"
    deal.discount_text = deal_data.get("discount_text")
    deal.pct_off = deal_data.get("pct_off")
    deal.valid_from = deal_data.get("valid_from")
    deal.valid_until = deal_data.get("valid_until")
    deal.terms = deal_data.get("terms")
