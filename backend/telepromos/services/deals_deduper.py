import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from commons.llm import OPENROUTER_EXTRACTION_MODELS, get_async_openrouter_client
from commons.logger import logger
from telepromos.models import Deal, DealPost


@dataclass
class DealDedupeResult:
    duplicate: bool
    matched_deal_id: UUID | None = None
    reason: str = ""
    confidence: str | None = None
    candidates_checked: int = 0
    llm_called: bool = False


def _serialize_deal(deal: Deal, post: DealPost | None) -> dict:
    return {
        "id": str(deal.id),
        "title": deal.title,
        "venue_name": deal.venue_name,
        "discount_text": deal.discount_text,
        "pct_off": deal.pct_off,
        "valid_from": deal.valid_from.isoformat() if deal.valid_from else None,
        "valid_until": deal.valid_until.isoformat() if deal.valid_until else None,
        "terms": deal.terms,
        "description": deal.description,
        "post_caption": (post.caption[:1200] if post and post.caption else None),
    }


async def _load_active_candidates(
    session: AsyncSession,
    *,
    brand_id: UUID,
    ignore_deal_id: UUID | None = None,
    limit: int = 30,
) -> list[tuple[Deal, DealPost | None]]:
    now = datetime.now(timezone.utc)
    stmt = (
        select(Deal, DealPost)
        .outerjoin(DealPost, DealPost.id == Deal.source_post_id)
        .where(Deal.brand_id == brand_id)
        .where(or_(Deal.valid_until.is_(None), Deal.valid_until >= now))
        .order_by(Deal.created_at.desc())
        .limit(limit)
    )
    if ignore_deal_id is not None:
        stmt = stmt.where(Deal.id != ignore_deal_id)
    result = await session.execute(stmt)
    return [(deal, post) for deal, post in result.all()]


def _parse_json(text: str | None) -> dict:
    if not text or not text.strip():
        raise ValueError("Empty LLM response")
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped[:4].lower() == "json":
            stripped = stripped[4:].strip()
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        start, end = stripped.find("{"), stripped.rfind("}")
        if start == -1 or end <= start:
            raise
        data = json.loads(stripped[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object")
    return data


async def check_deal_duplicate(
    session: AsyncSession,
    *,
    brand_id: UUID | None,
    deal_data: dict,
    caption: str | None,
    ignore_deal_id: UUID | None = None,
) -> DealDedupeResult:
    if brand_id is None:
        return DealDedupeResult(duplicate=False, reason="no_brand")

    candidates = await _load_active_candidates(session, brand_id=brand_id, ignore_deal_id=ignore_deal_id)
    if not candidates:
        return DealDedupeResult(duplicate=False, reason="no_active_candidates", candidates_checked=0)

    try:
        client = get_async_openrouter_client()
    except Exception as e:
        logger.warning("Deal dedupe LLM unavailable; continuing without skip: {}", e)
        return DealDedupeResult(duplicate=False, reason="llm_unavailable", candidates_checked=len(candidates))

    payload = {
        "new_deal": {
            "title": deal_data.get("title"),
            "venue_name": deal_data.get("venue_name"),
            "brand_name": deal_data.get("brand_name"),
            "discount_text": deal_data.get("discount_text"),
            "pct_off": deal_data.get("pct_off"),
            "valid_from": str(deal_data.get("valid_from")) if deal_data.get("valid_from") else None,
            "valid_until": str(deal_data.get("valid_until")) if deal_data.get("valid_until") else None,
            "terms": deal_data.get("terms"),
            "description": deal_data.get("description"),
            "post_caption": (caption[:1500] if caption else None),
        },
        "existing_active_deals": [_serialize_deal(deal, post) for deal, post in candidates],
    }

    prompt = f"""You check whether a newly extracted Singapore promo deal is a duplicate of an existing active deal for the same brand.

Return ONLY valid JSON:
{{"duplicate": true|false, "matched_deal_id": "uuid-or-null", "confidence": "high"|"medium"|"low", "reason": "short reason"}}

Rules:
- Mark duplicate=true only when the new post is the same promo/deal as an existing active deal (including reminder/repost/reshare of the same promo).
- Mark duplicate=false when it is a different promo, different mechanic, different benefit, different validity period/promo cycle, or unclear.
- Compare title, discount, validity dates, terms, description, and post caption.
- If uncertain, return duplicate=false.
- matched_deal_id must be one of the provided existing deal ids or null.

Input JSON:
{json.dumps(payload, ensure_ascii=False)}
"""

    for model in OPENROUTER_EXTRACTION_MODELS[:2]:
        try:
            resp = await client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": "You dedupe deals. Return only valid JSON."},
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0,
                max_tokens=300,
            )
            if not resp.choices:
                continue
            data = _parse_json(resp.choices[0].message.content)
            duplicate = data.get("duplicate") is True
            confidence = str(data.get("confidence") or "").lower() or None
            reason = str(data.get("reason") or "")
            matched = data.get("matched_deal_id")
            matched_id = None
            if isinstance(matched, str) and matched:
                try:
                    matched_id = UUID(matched)
                except ValueError:
                    matched_id = None
            candidate_ids = {deal.id for deal, _ in candidates}
            if matched_id not in candidate_ids:
                matched_id = None
            if duplicate and matched_id is None:
                # No confident match target; be safe.
                return DealDedupeResult(False, None, "duplicate_without_valid_match", confidence, len(candidates), True)
            if duplicate and confidence not in {"high", "medium"}:
                return DealDedupeResult(False, matched_id, "duplicate_low_confidence", confidence, len(candidates), True)
            return DealDedupeResult(duplicate, matched_id, reason, confidence, len(candidates), True)
        except Exception as e:
            logger.warning("Deal dedupe LLM failed on {}: {}", model, e)

    logger.warning("Deal dedupe LLM failed for brand {}; continuing without skip", brand_id)
    return DealDedupeResult(False, None, "llm_failed", None, len(candidates), True)
