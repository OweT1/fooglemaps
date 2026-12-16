import httpx
from typing import Optional

from commons import settings
from commons.logger import logger

_SUSPICIOUS_CENTER = (1.2931, 103.8558)


def _is_suspicious_centroid(lat: float | None, lng: float | None) -> bool:
    if lat is None or lng is None:
        return True
    return abs(lat - _SUSPICIOUS_CENTER[0]) < 0.02 and abs(lng - _SUSPICIOUS_CENTER[1]) < 0.02


async def geocode_location(location_name: str) -> tuple[Optional[float], Optional[float], Optional[str]]:
    api_key = settings.google_maps_api_key
    if not api_key:
        logger.warning("GOOGLE_MAPS_API_KEY not set, skipping geocoding")
        return None, None, None

    params = {
        "address": location_name,
        "key": api_key,
        "region": "sg",
        "components": "country:SG",
    }

    async with httpx.AsyncClient() as client:
        try:
            resp = await client.get(
                "https://maps.googleapis.com/maps/api/geocode/json",
                params=params,
                timeout=10,
            )
            data = resp.json()
        except Exception as e:
            logger.error("Geocoding request failed for '{}': {}", location_name, e)
            return None, None, None

    if data.get("status") != "OK" or not data.get("results"):
        logger.warning("Geocoding returned no results for '{}': {}", location_name, data.get("status"))
        places = await search_places(f"{location_name}, Singapore", limit=1)
        if places:
            place = places[0]
            logger.debug(
                "Places fallback for '{}' -> ({}, {}): {}",
                location_name,
                place.get("lat"),
                place.get("lng"),
                place.get("address"),
            )
            return place.get("lat"), place.get("lng"), place.get("address")
        return None, None, None

    result = data["results"][0]
    lat = result["geometry"]["location"]["lat"]
    lng = result["geometry"]["location"]["lng"]
    address = result.get("formatted_address")
    logger.debug("Geocoded '{}' -> ({}, {}): {}", location_name, lat, lng, address)
    return lat, lng, address


async def search_places(query: str, limit: int = 20) -> list[dict]:
    """Resolve a brand/outlet query to concrete Singapore places.

    Uses Places API (New) Text Search. Returns unique outlets with name/address/lat/lng.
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
            body = {
                "textQuery": query,
                "regionCode": "SG",
                "pageSize": min(20, max(1, limit - len(results))),
                "pageToken": next_token,
            }

    logger.info("Place search '{}' -> {} outlets", query, len(results))
    return results
