import json

DEAL_EXTRACTION_SYSTEM_PROMPT = (
    "You extract deals and their categories from Instagram captions. Return only valid JSON."
)

DEAL_EXTRACTION_PROMPT = """You are a deals extractor for Singapore Instagram captions. Given a caption, extract the promotion/deal being advertised.

Return ONLY valid JSON with these fields:
- "title": short promotional headline (e.g. "15% off weekday lunch")
- "brand_name": canonical merchant/brand name (required if the caption advertises a deal). For a single local venue, brand_name can be the same as venue_name.
- "venue_name": the venue or brand where the deal is available (required if the caption advertises a deal)
- "category": exactly one of "food", "skincare", "others", "new_openings"
- "address": any location descriptor (street, mall, neighbourhood, area) mentioned
- "locations": array of outlet/location objects where the promo is VALID / redeemable. Each object: {"venue_name": string|null, "address": string|null}. Use [] when not specified.
- "excluded_locations": array of outlets explicitly excluded by the promo (e.g. "all outlets except Jewel", "not valid at Changi Airport"). Same object shape as locations. Use [] when none.
- "applies_to_all_outlets": true when the deal clearly applies to all outlets/branches islandwide (e.g. "all outlets", "all stores islandwide"), including "all outlets except ..."; otherwise false
- "outlet_search_query": when applies_to_all_outlets is true, a concise Google Maps place-search query to find outlets in Singapore (e.g. "Shake Shack Singapore"), otherwise null
- "discount_text": the discount as written in the caption (e.g. "Buy 1 Get 1 Free")
- "pct_off": integer 0-100 for a straight percentage discount if stated, otherwise null (BOGO and other non-percentage offers must be null)
- "valid_from": deal start date in ISO-8601 (YYYY-MM-DD) if stated, otherwise null
- "valid_until": deal end date in ISO-8601 (YYYY-MM-DD) if stated, otherwise null
- "terms": any conditions (minimum spend, time windows, exclusions) mentioned
- "description": 1-2 sentence summary of the deal

Rules:
- If the caption is not advertising a deal/promotion, set brand_name and venue_name to null.
- brand_name should be the stable merchant/brand identity used across outlets (e.g. "Shake Shack"), not a specific outlet name.
- Use "new_openings" when the caption announces a newly opened venue or grand opening, even if it is a food or skincare venue.
- Otherwise use "food" for eateries, cafes, restaurants, hawker stalls and edible products, "skincare" for beauty/skincare/cosmetics products, and "others" for everything else.
- Prefer explicit dates stating the deal's validity; for "while stocks last" or no end date stated, keep valid_until null.
- Only include outlets in `locations` when the promo is actually valid there.
- If outlets are mentioned only as examples/highlights/special-item locations but the promo is broader, do NOT treat them as the only valid outlets; use applies_to_all_outlets/outlet_search_query instead.
- Put "except/not valid at ..." outlets in `excluded_locations`, not `locations`.
- If multiple specific outlets are listed, include each in locations and keep venue_name as the brand name.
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
