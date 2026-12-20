#!/usr/bin/env python3
"""Re-extract all active deals from their stored Instagram posts.

Usage (from backend/):
  uv run python scripts/reextract_active_deals.py --dry-run
  uv run python scripts/reextract_active_deals.py
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import or_, select  # noqa: E402

from commons.db import get_db_session  # noqa: E402
from commons.db.session import close_session_factory  # noqa: E402
from commons.logger import logger  # noqa: E402
from telepromos.models import Deal, DealPost  # noqa: E402
from telepromos.services.deals_ingestor import reextract_deal_post  # noqa: E402


async def main(dry_run: bool) -> int:
    now = datetime.now(timezone.utc)
    db = get_db_session()
    try:
        session = await anext(db)
        try:
            rows = (
                await session.execute(
                    select(
                        Deal.id.label("deal_id"),
                        Deal.title,
                        Deal.source_post_id,
                        DealPost.id.label("post_id"),
                        DealPost.shortcode,
                        DealPost.ingest_status,
                    )
                    .outerjoin(DealPost, DealPost.id == Deal.source_post_id)
                    .where(or_(Deal.valid_until.is_(None), Deal.valid_until >= now))
                    .order_by(Deal.created_at.desc())
                )
            ).all()

            targets: dict[str, dict] = {}
            missing_source = 0
            for row in rows:
                if not row.source_post_id:
                    missing_source += 1
                    continue
                key = str(row.post_id or row.source_post_id)
                targets.setdefault(
                    key,
                    {
                        "post_id": row.source_post_id,
                        "shortcode": row.shortcode,
                        "deals": [],
                    },
                )
                targets[key]["deals"].append(
                    {
                        "id": str(row.deal_id),
                        "title": row.title,
                        "ingest_status": row.ingest_status,
                    }
                )

            print(
                f"Found {len(rows)} active deal(s) across {len(targets)} source post(s); "
                f"{missing_source} active deal(s) lack a source post"
            )
            for target in targets.values():
                deal_titles = ", ".join(deal["title"] or "?" for deal in target["deals"])
                print(
                    f"- post={target['shortcode'] or target['post_id']} "
                    f"deal_count={len(target['deals'])} titles={deal_titles!r}"
                )

            if not targets:
                return 0
            if dry_run:
                print("Dry run; no changes made.")
                return 0

            ok = 0
            failed = 0
            post_ids = [target["post_id"] for target in targets.values()]
            result = await session.execute(select(DealPost).where(DealPost.id.in_(post_ids)))
            posts = {str(post.id): post for post in result.scalars().all()}

            for key, target in targets.items():
                post = posts.get(key)
                if not post:
                    failed += 1
                    logger.warning("Source post {} for active deals is missing", key)
                    print(f"SKIP post={target['shortcode'] or key}: source post row missing")
                    continue
                try:
                    created = await reextract_deal_post(post, session)
                    await session.commit()
                    ok += 1
                    print(f"REEXTRACTED post={post.shortcode} -> {len(created)} deal row(s)")
                except Exception as e:
                    await session.rollback()
                    failed += 1
                    logger.exception("Failed to re-extract active-deal post {}", post.shortcode)
                    print(f"ERROR post={post.shortcode}: {e}")

            print(f"Done. reextracted={ok} failed={failed}")
            return 1 if failed else 0
        finally:
            await db.aclose()
    finally:
        await close_session_factory()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="List matches without reextracting")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(dry_run=args.dry_run)))
