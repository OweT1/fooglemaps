import json
from pathlib import Path
from typing import Optional

import httpx

from commons import settings
from commons.logger import logger

_GEO_CONFIG = json.loads((Path(__file__).resolve().parent / "geo_config.json").read_text())
_SINGAPORE_CENTER = _GEO_CONFIG["singapore_center"]
SINGAPORE_CENTER_LAT = float(_SINGAPORE_CENTER["lat"])
SINGAPORE_CENTER_LNG = float(_SINGAPORE_CENTER["lng"])
_SINGAPORE_BOUNDS = _GEO_CONFIG["singapore_bounds"]
SINGAPORE_MIN_LAT = float(_SINGAPORE_BOUNDS["min_lat"])
SINGAPORE_MAX_LAT = float(_SINGAPORE_BOUNDS["max_lat"])
SINGAPORE_MIN_LNG = float(_SINGAPORE_BOUNDS["min_lng"])
SINGAPORE_MAX_LNG = float(_SINGAPORE_BOUNDS["max_lng"])
_SUSPICIOUS_CENTROID_CONFIG = _GEO_CONFIG["suspicious_centroid"]
SUSPICIOUS_CENTER_LAT = float(_SUSPICIOUS_CENTROID_CONFIG["lat"])
SUSPICIOUS_CENTER_LNG = float(_SUSPICIOUS_CENTROID_CONFIG["lng"])
SUSPICIOUS_CENTER_TOLERANCE = float(_SUSPICIOUS_CENTROID_CONFIG["tolerance"])
_SUSPICIOUS_CENTER = (SUSPICIOUS_CENTER_LAT, SUSPICIOUS_CENTER_LNG)


def _is_suspicious_centroid(lat: float | None, lng: float | None) -> bool:
    if lat is None or lng is None:
        return True
    return (
        abs(lat - _SUSPICIOUS_CENTER[0]) < SUSPICIOUS_CENTER_TOLERANCE
        and abs(lng - _SUSPICIOUS_CENTER[1]) < SUSPICIOUS_CENTER_TOLERANCE
    )


def is_in_singapore(lat: float | None, lng: float | None) -> bool:
    if lat is None or lng is None:
        return False
    return SINGAPORE_MIN_LAT <= float(lat) <= SINGAPORE_MAX_LAT and SINGAPORE_MIN_LNG <= float(lng) <= SINGAPORE_MAX_LNG


async def resolve_place(location_name: str) -> dict | None:
    """Resolve a location name to the top Places API (New) result."""
    query = (location_name or "").strip()
    if not query:
        return None
    if "singapore" not in query.lower():
        query = f"{query}, Singapore"
    places = await search_places(query, limit=1)
    if not places:
        logger.warning("No place results for '{}'", location_name)
        return None
    place = places[0]
    logger.debug(
        "Resolved '{}' -> ({}, {}): {}",
        location_name,
        place.get("lat"),
        place.get("lng"),
        place.get("address"),
    )
    return place


async def geocode_location(location_name: str) -> tuple[Optional[float], Optional[float], Optional[str]]:
    """Resolve a location name to coordinates/address using Places API (New) Text Search."""
    place = await resolve_place(location_name)
    if not place:
        return None, None, None
    return place.get("lat"), place.get("lng"), place.get("address")


async def search_places(
    query: str,
    limit: int = 20,
    location_restriction: dict | None = None,
) -> list[dict]:
    """Resolve a brand/outlet query to concrete Singapore places.

    Uses Places API (New) Text Search. Returns unique outlets with name/address/lat/lng.
    Text Search returns at most 60 results (3 pages) per query.
    """
    api_key = settings.google_maps_api_key
    if not api_key:
        logger.warning("GOOGLE_MAPS_API_KEY not set, skipping place search")
        return []

    url = "https://places.googleapis.com/v1/places:searchText"
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": "places.id,places.displayName,places.formattedAddress,places.location,nextPageToken",
    }
    body: dict[str, object] = {
        "textQuery": query,
        "regionCode": "SG",
        "pageSize": min(20, max(1, limit)),
    }
    if location_restriction:
        body["locationRestriction"] = location_restriction
    results: list[dict] = []
    seen: set[str] = set()

    async with httpx.AsyncClient() as client:
        while len(results) < limit:
            try:
                resp = await client.post(url, headers=headers, json=body, timeout=10)
                data = resp.json()
            except Exception as e:
                logger.error("Place search failed for '{}': {}", query, e)
                break

            if resp.status_code != 200:
                logger.warning(
                    "Place search returned {} for '{}': {}",
                    resp.status_code,
                    query,
                    data.get("error", {}).get("message") or data,
                )
                break

            places = data.get("places") or []
            if not places and not data.get("nextPageToken"):
                break

            for item in places:
                location = item.get("location") or {}
                lat = location.get("latitude")
                lng = location.get("longitude")
                if lat is None or lng is None:
                    continue
                place_id = item.get("id") or f"{lat},{lng}"
                if place_id in seen:
                    continue
                seen.add(place_id)
                display_name = (item.get("displayName") or {}).get("text") or query
                results.append(
                    {
                        "place_id": place_id,
                        "name": display_name,
                        "address": item.get("formattedAddress"),
                        "lat": float(lat),
                        "lng": float(lng),
                    }
                )
                if len(results) >= limit:
                    break

            next_token = data.get("nextPageToken")
            if not next_token or len(results) >= limit:
                break
            next_body: dict[str, object] = {
                "textQuery": query,
                "regionCode": "SG",
                "pageSize": min(20, max(1, limit - len(results))),
                "pageToken": next_token,
            }
            if location_restriction:
                next_body["locationRestriction"] = location_restriction
            body = next_body

    logger.info("Place search '{}' -> {} outlets", query, len(results))
    return results


def _rect(low_lat: float, low_lng: float, high_lat: float, high_lng: float) -> dict:
    return {
        "rectangle": {
            "low": {"latitude": low_lat, "longitude": low_lng},
            "high": {"latitude": high_lat, "longitude": high_lng},
        }
    }


async def search_places_sg(query: str, max_results: int = 200) -> list[dict]:
    """Search Singapore with grid fallback when a query hits the 60-result cap."""
    # Broad query first (fast path for brands with <=60 outlets).
    results = await search_places(query, limit=min(60, max_results))
    if len(results) < 60 or max_results <= 60:
        return results[:max_results]

    logger.info("Place search '{}' hit 60-result cap; splitting Singapore grid", query)
    seen = {r["place_id"] for r in results if r.get("place_id")}
    # Singapore bounding box.
    queue = [(SINGAPORE_MIN_LAT, SINGAPORE_MIN_LNG, SINGAPORE_MAX_LAT, SINGAPORE_MAX_LNG, 0)]
    while queue and len(results) < max_results:
        low_lat, low_lng, high_lat, high_lng, depth = queue.pop(0)
        rect = _rect(low_lat, low_lng, high_lat, high_lng)
        batch = await search_places(query, limit=60, location_restriction=rect)
        for item in batch:
            place_id = item.get("place_id")
            if not place_id or place_id in seen:
                continue
            seen.add(place_id)
            results.append(item)
            if len(results) >= max_results:
                break
        # If this cell is capped, subdivide (guard depth to avoid runaway calls).
        if len(batch) >= 60 and depth < 3 and len(results) < max_results:
            mid_lat = (low_lat + high_lat) / 2
            mid_lng = (low_lng + high_lng) / 2
            queue.extend(
                [
                    (low_lat, low_lng, mid_lat, mid_lng, depth + 1),
                    (low_lat, mid_lng, mid_lat, high_lng, depth + 1),
                    (mid_lat, low_lng, high_lat, mid_lng, depth + 1),
                    (mid_lat, mid_lng, high_lat, high_lng, depth + 1),
                ]
            )

    logger.info("Place search '{}' (grid) -> {} outlets", query, len(results))
    return results[:max_results]

