import json

DEAL_EXTRACTION_SYSTEM_PROMPT = (
    "You extract deals and their categories from Instagram captions. Return only valid JSON."
)

DEAL_EXTRACTION_PROMPT = """You are a deals extractor for Singapore Instagram captions. Given a caption, extract the promotion/deal being advertised.

Return ONLY valid JSON with these fields:
- "title": short promotional headline (e.g. "15% off weekday lunch")
- "brand_name": canonical merchant/brand/advertiser running the main promotion (required if the caption advertises a deal). For an app/website/online platform advertising third-party vouchers, use the platform name (e.g. "Snatch It"), not the partner food brands. For a single local venue, brand_name can be the same as venue_name.
- "venue_name": the advertiser/brand where the main deal is offered (required if the caption advertises a deal). Use the platform name for app/online-platform deals, not a partner merchant or redemption outlet.
- "category": exactly one of "food", "skincare", "others", "new_openings"
- "address": any location descriptor (street, mall, neighbourhood, area) for the advertised brand's own outlets; null for online-platform deals
- "locations": array of outlet/location objects where the promo is VALID / redeemable at the advertised brand's own physical outlets. Each object: {"venue_name": string|null, "address": string|null}. Use [] when not specified, when is_online_platform is true, or when locations only describe partner/example redemption outlets.
- "excluded_locations": array of outlets explicitly excluded by the promo (e.g. "all outlets except Jewel", "not valid at Changi Airport"). Same object shape as locations. Use [] when none.
- "applies_to_all_outlets": true when the deal clearly applies to all outlets/branches islandwide (e.g. "all outlets", "all stores islandwide"), including "all outlets except ..."; otherwise false
- "outlet_search_query": when applies_to_all_outlets is true, a concise Google Maps place-search query to find outlets in Singapore (e.g. "Shake Shack Singapore"), otherwise null
- "is_online_platform": true when the main advertiser is a digital app, website, or voucher platform (e.g. Snatch It, GrabFood, Deliveroo, ShopBack) offering deals across different partner merchants, or when sign-up/download/code entry happens in an app; otherwise false
- "has_physical_locations": false when the advertised brand/offer has no physical outlets at all (e.g. online-only seller, digital service, home-based business, or app/platform deal); otherwise true
- "discount_text": the discount as written in the caption (e.g. "Buy 1 Get 1 Free")
- "pct_off": integer 0-100 for a straight percentage discount if stated, otherwise null (BOGO and other non-percentage offers must be null)
- "valid_from": deal start date in ISO-8601 (YYYY-MM-DD) if stated, otherwise null
- "valid_until": deal end date in ISO-8601 (YYYY-MM-DD) if stated, otherwise null
- "terms": any conditions (minimum spend, time windows, exclusions) mentioned
- "description": 1-2 sentence summary of the deal

Rules:
- Identify the entity actually advertising/issuing the main promotion (often the posting account or the platform named with a download/referral CTA). Use that entity as brand_name and venue_name; do not substitute partner brands or individual outlets mentioned as examples, freebies, or "also available" offers.
- If the caption advertises one main cross-brand offer from an app/platform (e.g. "download X with code Y for free treats at partner A and B"), extract the platform's sign-up/referral/voucher offer as the single main deal, not separate deals or locations for each partner food brand.
- When is_online_platform is true or has_physical_locations is false, set brand_name and venue_name to the advertiser/platform name, locations and excluded_locations to [], applies_to_all_outlets to false, outlet_search_query to null, and address to null. Put partner brands, free items, and redemption notes in description/terms only; classify by the advertiser (usually "others"), not by the listed partner food brands.
- If the caption is not advertising a deal/promotion, set brand_name and venue_name to null.
- brand_name should be the stable merchant/brand identity used across outlets (e.g. "Shake Shack"), not a specific outlet name.
- Use "new_openings" when the caption announces a newly opened venue or grand opening, even if it is a food or skincare venue.
- Otherwise use "food" for eateries, cafes, restaurants, hawker stalls and edible products, "skincare" for beauty/skincare/cosmetics products, and "others" for everything else.
- Prefer explicit dates stating the deal's validity; for "while stocks last" or no end date stated, keep valid_until null.
- Only include outlets in `locations` when the promo is actually valid at the advertised brand's own physical outlets.
- If outlets are mentioned only as examples/highlights/special-item/partner-redemption locations but the promo is broader or issued by another entity, do NOT treat them as the deal's locations.
- If outlets are mentioned only as examples/highlights/special-item locations but the advertiser's own promo is broader, do NOT treat them as the only valid outlets; use applies_to_all_outlets/outlet_search_query instead.
- Put "except/not valid at ..." outlets in `excluded_locations`, not `locations`.
- If the advertised brand itself has multiple specific physical outlets where its deal is valid, include each in locations and keep venue_name as the brand name.
- Do NOT guess outlet addresses. Only include addresses/locations explicitly stated.

Caption: {caption}"""

BRAND_MATCH_SYSTEM_PROMPT = "You compare brand names. Return only valid JSON."


def build_brand_match_prompt(
    *,
    extracted_name: str,
    candidate_canonical_name: str,
    candidate_normalized_name: str,
    caption: str | None,
) -> str:
    return f"""Decide if two merchant/brand names refer to the same Singapore brand.

Return ONLY valid JSON:
{{"same_brand": true|false, "confidence": "high"|"medium"|"low", "reason": "short reason"}}

Rules:
- same_brand=true only when they clearly refer to the same merchant brand.
- same_brand=false when they are different brands, different merchants, or unclear.
- Be conservative.

Extracted brand: {extracted_name}
Candidate brand: {candidate_canonical_name}
Candidate normalized: {candidate_normalized_name}
Caption excerpt: {(caption or '')[:500]}
"""


DEAL_DEDUPE_SYSTEM_PROMPT = "You dedupe deals. Return only valid JSON."


def build_deal_dedupe_prompt(payload: dict) -> str:
    return f"""You check whether a newly extracted Singapore promo deal is a duplicate of an existing active deal for the same brand.

Return ONLY valid JSON:
{{"duplicate": true|false, "matched_deal_id": "uuid-or-null", "confidence": "high"|"medium"|"low", "reason": "short reason"}}

Rules:
- Mark duplicate=true only when the new post is the same promo/deal as an existing active deal (including reminder/repost/reshare of the same promo).
- Mark duplicate=false when it is a different promo, different mechanic, different benefit, different validity period/promo cycle, or unclear.
- Compare title, discount, validity dates, terms, description, and post caption.
- If uncertain, return duplicate=false.
- matched_deal_id must be one of the provided existing deal ids or null.
- Keep reason under 120 characters.

Input JSON:
{json.dumps(payload, ensure_ascii=False)}
"""
