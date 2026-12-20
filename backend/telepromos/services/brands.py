import re
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from commons.logger import logger
from telepromos.models import DealBrand


AUTO_MATCH_THRESHOLD = 0.92
AMBIGUOUS_MIN_THRESHOLD = 0.75
AUTO_MATCH_GAP = 0.03
MAX_CANDIDATES = 5


@dataclass
class BrandResolution:
    brand: DealBrand
    matched: bool
    similarity: float | None = None
    reason: str = ""
    used_llm: bool = False


def normalize_brand_name(name: str | None) -> str:
    if not name:
        return ""
    value = name.casefold().strip()
    value = value.replace("&", " and ")
    value = re.sub(r"[^a-z0-9+.\-\s]", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    value = re.sub(r"\b(sg|singapore)\b", "", value).strip()
    value = re.sub(r"\s+", " ", value).strip(" -+. ")
    return value


async def _get_by_normalized_name(session: AsyncSession, normalized_name: str) -> DealBrand | None:
    result = await session.execute(
        select(DealBrand).where(DealBrand.normalized_name == normalized_name)
    )
    return result.scalar_one_or_none()


async def _search_candidates(session: AsyncSession, normalized_name: str) -> list[tuple[DealBrand, float]]:
    sim = func.similarity(DealBrand.normalized_name, normalized_name)
    stmt = (
        select(DealBrand, sim.label("sim"))
        .where(
            or_(
                DealBrand.normalized_name.op("%")(normalized_name),
                sim >= AMBIGUOUS_MIN_THRESHOLD,
            )
        )
        .order_by(sim.desc(), DealBrand.canonical_name.asc())
        .limit(MAX_CANDIDATES)
    )
    result = await session.execute(stmt)
    rows = []
    for brand, score in result.all():
        rows.append((brand, float(score or 0.0)))
    return rows


async def _create_brand(session: AsyncSession, *, name: str, normalized_name: str, search_query: str | None) -> DealBrand:
    existing = await _get_by_normalized_name(session, normalized_name)
    if existing:
        return existing
    brand = DealBrand(
        canonical_name=name[:500],
        normalized_name=normalized_name[:500],
        default_outlet_search_query=search_query[:500] if isinstance(search_query, str) and search_query else None,
    )
    try:
        async with session.begin_nested():
            session.add(brand)
            await session.flush()
        return brand
    except IntegrityError:
        existing = await _get_by_normalized_name(session, normalized_name)
        if existing is None:
            raise
        return existing


async def _llm_same_brand(*, extracted_name: str, candidate: DealBrand, caption: str | None) -> tuple[bool | None, str]:
    # Lazy import to avoid circulars and keep optional dependency surface small.
    try:
        from commons.llm import OPENROUTER_EXTRACTION_MODELS, get_async_openrouter_client
    except Exception:
        return None, "llm_unavailable"

    prompt = f"""Decide if two merchant/brand names refer to the same Singapore brand.

Return ONLY valid JSON:
{{"same_brand": true|false, "confidence": "high"|"medium"|"low", "reason": "short reason"}}

Rules:
- same_brand=true only when they clearly refer to the same merchant brand.
- same_brand=false when they are different brands, different merchants, or unclear.
- Be conservative.

Extracted brand: {extracted_name}
Candidate brand: {candidate.canonical_name}
Candidate normalized: {candidate.normalized_name}
Caption excerpt: {(caption or '')[:500]}
"""
    try:
        client = get_async_openrouter_client()
    except Exception:
        return None, "llm_unavailable"

    import json

    for model in OPENROUTER_EXTRACTION_MODELS[:2]:
        try:
            resp = await client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": "You compare brand names. Return only valid JSON."},
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0,
                max_tokens=300,
            )
            if not resp.choices:
                continue
            content = (resp.choices[0].message.content or "").strip()
            data = json.loads(content)
            if not isinstance(data, dict):
                continue
            same = data.get("same_brand")
            confidence = str(data.get("confidence") or "").lower()
            reason = str(data.get("reason") or "")
            if same is True and confidence in {"high", "medium"}:
                return True, reason or "llm_same_brand"
            if same is False:
                return False, reason or "llm_different_brand"
            return None, reason or "llm_uncertain"
        except Exception as e:
            logger.warning("Brand LLM match failed for '{}' vs '{}': {}", extracted_name, candidate.canonical_name, e)
    return None, "llm_failed"


async def resolve_brand(
    session: AsyncSession,
    *,
    extracted_brand_name: str | None,
    venue_name: str | None,
    caption: str | None = None,
    outlet_search_query: str | None = None,
) -> BrandResolution:
    raw_name = (extracted_brand_name or venue_name or "").strip()
    if not raw_name:
        raise ValueError("Cannot resolve brand without brand_name or venue_name")

    normalized_name = normalize_brand_name(raw_name)
    if not normalized_name:
        normalized_name = raw_name.casefold().strip()

    exact = await _get_by_normalized_name(session, normalized_name)
    if exact:
        return BrandResolution(brand=exact, matched=True, similarity=1.0, reason="exact_normalized")

    candidates = await _search_candidates(session, normalized_name)
    if candidates:
        top, top_sim = candidates[0]
        second_sim = candidates[1][1] if len(candidates) > 1 else 0.0
        if top_sim >= AUTO_MATCH_THRESHOLD and (top_sim - second_sim) >= AUTO_MATCH_GAP:
            logger.info("Brand auto-matched '{}' -> '{}' (sim={:.3f})", raw_name, top.canonical_name, top_sim)
            return BrandResolution(brand=top, matched=True, similarity=top_sim, reason="auto_similarity")

        if top_sim >= AMBIGUOUS_MIN_THRESHOLD:
            same, reason = await _llm_same_brand(extracted_name=raw_name, candidate=top, caption=caption)
            if same is True:
                logger.info("Brand LLM-matched '{}' -> '{}' (sim={:.3f})", raw_name, top.canonical_name, top_sim)
                return BrandResolution(brand=top, matched=True, similarity=top_sim, reason=reason, used_llm=True)
            if same is False:
                logger.info("Brand LLM rejected match '{}' vs '{}' (sim={:.3f})", raw_name, top.canonical_name, top_sim)
            else:
                logger.warning("Brand LLM uncertain for '{}' vs '{}' (sim={:.3f}); creating new brand", raw_name, top.canonical_name, top_sim)

    brand = await _create_brand(
        session,
        name=raw_name,
        normalized_name=normalized_name,
        search_query=outlet_search_query,
    )
    logger.info("Created brand '{}' ({})", brand.canonical_name, brand.id)
    return BrandResolution(brand=brand, matched=False, similarity=None, reason="created")
