#!/usr/bin/env python3
"""One-time: re-extract stored posts whose deals have the suspicious SG centroid.

Usage (from backend/):
  uv run python scripts/reingest_suspicious_centroid.py --dry-run
  uv run python scripts/reingest_suspicious_centroid.py
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from geoalchemy2 import Geometry, functions as geo_func  # noqa: E402
from sqlalchemy import cast, func, select  # noqa: E402
from sqlalchemy.orm import selectinload  # noqa: E402

from commons.db import get_db_session  # noqa: E402
from commons.db.session import close_session_factory  # noqa: E402
from commons.geocoder import SUSPICIOUS_CENTER_LAT, SUSPICIOUS_CENTER_LNG  # noqa: E402
from commons.logger import logger  # noqa: E402
from telepromos.models import Deal, DealLocation, DealPost  # noqa: E402
from telepromos.services.deals_ingestor import reextract_deal_post  # noqa: E402

SUSPICIOUS_CENTER = (SUSPICIOUS_CENTER_LAT, SUSPICIOUS_CENTER_LNG)
DEFAULT_TOLERANCE = 0.000


async def main(dry_run: bool, tolerance: float) -> int:
    lat0, lng0 = SUSPICIOUS_CENTER
    geom = cast(
        DealLocation.geom,
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
    )
    lat = geo_func.ST_Y(geom)
    lng = geo_func.ST_X(geom)

    db = get_db_session()
    try:
        session = await anext(db)
        try:
            rows = (
                await session.execute(
                    select(
                        DealLocation.id,
                        DealLocation.deal_id,
                        DealLocation.venue_name,
                        DealLocation.address,
                        lat.label("lat"),
                        lng.label("lng"),
                        Deal.source_post_id,
                        Deal.title,
                        DealPost.shortcode,
                    )
                    .join(Deal, Deal.id == DealLocation.deal_id)
                    .outerjoin(DealPost, DealPost.id == Deal.source_post_id)
                    .where(DealLocation.geom.is_not(None))
                    .where(func.abs(lat - lat0) <= tolerance)
                    .where(func.abs(lng - lng0) <= tolerance)
                    .order_by(Deal.created_at.desc())
                )
            ).all()

            if not rows:
                print(f"No locations found within +/-{tolerance} of {SUSPICIOUS_CENTER}")
                return 0

            # de-dupe by post (preferred) else deal
            targets: dict[str, dict] = {}
            for row in rows:
                key = str(row.source_post_id or row.deal_id)
                targets.setdefault(
                    key,
                    {
                        "deal_id": str(row.deal_id),
                        "post_id": str(row.source_post_id) if row.source_post_id else None,
                        "shortcode": row.shortcode,
                        "title": row.title,
                        "locations": [],
                    },
                )
                targets[key]["locations"].append(
                    {
                        "location_id": str(row.id),
                        "venue_name": row.venue_name,
                        "address": row.address,
                        "lat": float(row.lat) if row.lat is not None else None,
                        "lng": float(row.lng) if row.lng is not None else None,
                    }
                )

            print(
                f"Found {len(rows)} suspicious location(s) across {len(targets)} deal/post target(s) "
                f"within +/-{tolerance} of {SUSPICIOUS_CENTER}"
            )
            for t in targets.values():
                locs = ", ".join(
                    f"{l['venue_name'] or '?'} @ {l['address'] or '?'} ({l['lat']}, {l['lng']})"
                    for l in t["locations"]
                )
                print(
                    f"- deal={t['deal_id']} post={t['shortcode'] or t['post_id'] or 'none'} title={t['title']!r} :: {locs}"
                )

            if dry_run:
                print("Dry run; no changes made.")
                return 0

            ok = 0
            failed = 0
            post_ids = [t["post_id"] for t in targets.values() if t["post_id"]]
            posts = {}
            if post_ids:
                result = await session.execute(
                    select(DealPost)
                    .options(selectinload(DealPost.source))
                    .where(DealPost.id.in_(post_ids))
                )
                posts = {str(p.id): p for p in result.scalars().all()}

            for t in targets.values():
                if not t["post_id"]:
                    print(f"SKIP deal={t['deal_id']} has no source post; cannot reingest")
                    failed += 1
                    continue
                post = posts.get(t["post_id"])
                if not post:
                    print(f"SKIP deal={t['deal_id']} source post {t['post_id']} missing")
                    failed += 1
                    continue
                try:
                    created = await reextract_deal_post(post, session)
                    await session.commit()
                    ok += 1
                    print(
                        f"REINGESTED post={post.shortcode} deal={t['deal_id']} -> {len(created)} deal row(s)"
                    )
                except Exception as e:
                    await session.rollback()
                    failed += 1
                    logger.exception("Failed to reingest suspicious-centroid post {}", post.shortcode)
                    print(f"ERROR post={post.shortcode} deal={t['deal_id']}: {e}")

            print(f"Done. reingested={ok} failed={failed}")
            return 1 if failed else 0
        finally:
            await db.aclose()
    finally:
        await close_session_factory()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="List matches without reingesting")
    parser.add_argument(
        "--tolerance",
        type=float,
        default=DEFAULT_TOLERANCE,
        help=f"Lat/lng absolute tolerance in degrees (default: {DEFAULT_TOLERANCE})",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(dry_run=args.dry_run, tolerance=args.tolerance)))
