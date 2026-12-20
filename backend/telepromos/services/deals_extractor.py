import asyncio
import json
from datetime import datetime

from pydantic import BaseModel, Field

from commons.llm import (
    get_async_openrouter_client,
    OPENROUTER_EXTRACTION_MODELS
)
from commons.logger import logger

EXTRACTION_PROMPT = """You are a deals extractor for Singapore Instagram captions. Given a caption, extract the promotion/deal being advertised.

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

SYSTEM_PROMPT = (
    "You extract deals and their categories from Instagram captions. Return only valid JSON."
)

DEAL_CATEGORIES = ("food", "skincare", "others", "new_openings")

# Each model gets this many attempts (with backoff) before moving to the next.
RETRIES_PER_MODEL = 3
# Simple exponential backoff between attempts (2s, 4s, 8s, ... capped).
BACKOFF_BASE_SECONDS = 2.0
BACKOFF_MAX_SECONDS = 16.0


class ExtractedLocation(BaseModel):
    venue_name: str | None = None
    address: str | None = None


class ExtractedDeal(BaseModel):
    title: str | None = None
    brand_name: str | None = None
    venue_name: str | None = None
    category: str | None = None
    address: str | None = None
    locations: list[ExtractedLocation] = Field(default_factory=list)
    excluded_locations: list[ExtractedLocation] = Field(default_factory=list)
    applies_to_all_outlets: bool = False
    outlet_search_query: str | None = None
    discount_text: str | None = None
    pct_off: int | None = None
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    terms: str | None = None
    description: str | None = None


_EMPTY_RESULT: dict = {}


def _parse_json(text: str | None) -> dict:
    if not text or not text.strip():
        raise ValueError("Empty LLM response")

    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped[:3].lower() == "json":
            stripped = stripped[3:].lstrip("\n")

    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        # Reasoning models sometimes wrap the object in prose; retry on the
        # outermost braces before giving up on this attempt.
        start, end = stripped.find("{"), stripped.rfind("}")
        if start == -1 or end <= start:
            raise ValueError(f"Unparseable LLM response: {stripped[:150]!r}")
        try:
            data = json.loads(stripped[start : end + 1])
        except json.JSONDecodeError as e:
            raise ValueError(f"Unparseable LLM response: {stripped[:150]!r}") from e

    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object, got {type(data).__name__}")
    return data


async def extract_deal_from_caption(caption: str) -> dict:
    prompt = EXTRACTION_PROMPT.replace("{caption}", caption[:2000])

    try:
        client = get_async_openrouter_client()
    except ValueError:
        return dict(_EMPTY_RESULT)

    total_models = len(OPENROUTER_EXTRACTION_MODELS)
    for model_index, model in enumerate(OPENROUTER_EXTRACTION_MODELS, start=1):
        for attempt in range(RETRIES_PER_MODEL):
            if attempt:
                delay = min(BACKOFF_BASE_SECONDS * (2 ** (attempt - 1)), BACKOFF_MAX_SECONDS)
                logger.debug(
                    "Backing off {}s before retry {}/{} with {}",
                    delay,
                    attempt + 1,
                    RETRIES_PER_MODEL,
                    model,
                )
                await asyncio.sleep(delay)

            try:
                resp = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": prompt},
                    ],
                    response_format={"type": "json_object"},
                    temperature=0.1,
                    # Reasoning tokens count toward max_tokens, so leave headroom.
                    max_tokens=4000,
                    extra_body={"reasoning": {"enabled": True}},
                )
                # The free tier intermittently returns choices=None upstream.
                if not resp.choices:
                    raise ValueError("LLM returned no choices")
                data = ExtractedDeal.model_validate(
                    _parse_json(resp.choices[0].message.content)
                ).model_dump()
                _clamp(data)
                logger.debug("Extracted deal with {}: {}", model, data)
                return data
            except Exception as e:
                logger.warning(
                    "Deal LLM extraction with {} failed (attempt {}/{}, model {}/{}): {}",
                    model,
                    attempt + 1,
                    RETRIES_PER_MODEL,
                    model_index,
                    total_models,
                    e,
                )

    logger.error(
        "Deal LLM extraction failed for all {} models ({} attempts each), returning empty result",
        total_models,
        RETRIES_PER_MODEL,
    )
    return dict(_EMPTY_RESULT)


def _clamp(data: dict) -> None:
    category = data.get("category")
    if isinstance(category, str):
        value = category.strip().lower().replace("-", "_").replace(" ", "_")
        if value == "new_opening":
            value = "new_openings"
        data["category"] = value if value in DEAL_CATEGORIES else "others"
    else:
        data["category"] = "others"
    for key in ("title", "brand_name", "venue_name", "discount_text", "outlet_search_query"):
        value = data.get(key)
        if isinstance(value, str):
            value = value.strip()
            if len(value) > 500:
                value = value[:500]
            data[key] = value or None
    if not data.get("brand_name"):
        data["brand_name"] = data.get("venue_name")
    pct_off = data.get("pct_off")
    if pct_off is not None:
        try:
            data["pct_off"] = max(0, min(100, int(pct_off)))
        except (TypeError, ValueError):
            data["pct_off"] = None
    locations = data.get("locations")
    cleaned: list[dict] = []
    if isinstance(locations, list):
        for item in locations[:20]:
            if not isinstance(item, dict):
                continue
            venue = item.get("venue_name")
            address = item.get("address")
            if isinstance(venue, str):
                venue = venue.strip()[:500] or None
            else:
                venue = None
            if isinstance(address, str):
                address = address.strip() or None
            else:
                address = None
            if venue or address:
                cleaned.append({"venue_name": venue, "address": address})
    data["locations"] = cleaned
    data["applies_to_all_outlets"] = bool(data.get("applies_to_all_outlets"))
    if not data["applies_to_all_outlets"]:
        # keep query only when explicitly applicable; avoids accidental fan-out
        data["outlet_search_query"] = data.get("outlet_search_query")
