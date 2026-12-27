import json
import re
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from commons.llm import OPENROUTER_EXTRACTION_MODELS, get_async_openrouter_client
from commons.logger import logger
from telepromos.helpers import parse_json_object, utc_now
from telepromos.models import Deal, DealPost
from telepromos.prompts import DEAL_DEDUPE_SYSTEM_PROMPT, build_deal_dedupe_prompt
from telepromos.schemas import DealDedupeResult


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
    now = utc_now()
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

    prompt = build_deal_dedupe_prompt(payload)

    for model in OPENROUTER_EXTRACTION_MODELS[:2]:
        try:
            resp = await client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": DEAL_DEDUPE_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0,
                max_tokens=500,
            )
            if not resp.choices:
                continue
            raw = resp.choices[0].message.content
            try:
                data = parse_json_object(raw)
            except ValueError:
                # Some models occasionally truncate the JSON tail (reason/confidence).
                # Recover the fields we need so dedupe can still make a safe decision.
                text = (raw or "").strip()
                dup_match = re.search(r'"duplicate"\s*:\s*(true|false)', text, re.IGNORECASE)
                id_match = re.search(
                    r'"matched_deal_id"\s*:\s*"([0-9a-fA-F-]{36})"',
                    text,
                )
                if not dup_match:
                    raise
                data = {
                    "duplicate": dup_match.group(1).lower() == "true",
                    "matched_deal_id": id_match.group(1) if id_match else None,
                    "confidence": "low",
                    "reason": "recovered_from_truncated_json",
                }
                logger.warning("Recovered truncated dedupe JSON from {}", model)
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
