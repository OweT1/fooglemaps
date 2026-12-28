import asyncio

from commons.llm import (
    get_async_openrouter_client,
    OPENROUTER_EXTRACTION_MODELS
)
from commons.logger import logger
from telepromos.helpers import parse_json_object
from telepromos.prompts import DEAL_EXTRACTION_PROMPT, DEAL_EXTRACTION_SYSTEM_PROMPT
from telepromos.schemas import ExtractedDeal

DEAL_CATEGORIES = ("food", "skincare", "others", "new_openings")

# Each model gets this many attempts (with backoff) before moving to the next.
RETRIES_PER_MODEL = 3
# Simple exponential backoff between attempts (2s, 4s, 8s, ... capped).
BACKOFF_BASE_SECONDS = 2.0
BACKOFF_MAX_SECONDS = 16.0


_EMPTY_RESULT: dict = {}


async def extract_deal_from_caption(caption: str) -> dict:
    prompt = DEAL_EXTRACTION_PROMPT.replace("{caption}", caption[:2000])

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
                        {"role": "system", "content": DEAL_EXTRACTION_SYSTEM_PROMPT},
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
                    parse_json_object(resp.choices[0].message.content)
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
    data["is_online_platform"] = bool(data.get("is_online_platform"))
    data["has_physical_locations"] = bool(data.get("has_physical_locations", True))
    if data["is_online_platform"] or not data["has_physical_locations"]:
        data["locations"] = []
        data["excluded_locations"] = []
        data["address"] = None
        data["applies_to_all_outlets"] = False
        data["outlet_search_query"] = None
