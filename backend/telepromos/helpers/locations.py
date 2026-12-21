from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from telepromos.models import DealBrandLocation


def normalize_location_text(value: str | None) -> str:
    return " ".join((value or "").casefold().split()).strip()


def is_generic_sg_location(address: str | None) -> bool:
    if not address:
        return False
    value = address.strip().lower().rstrip(".")
    if value in {"singapore", "sg", "singapore, singapore"}:
        return True
    generic_markers = (
        "islandwide",
        "island wide",
        "multiple locations",
        "various locations",
        "nationwide",
        "all participating",
    )
    if any(marker in value for marker in generic_markers):
        return True
    if "all " in value and any(token in value for token in ("outlet", "store", "location", "branch")):
        return True
    return False


def location_dicts(deal_data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    return [item for item in (deal_data.get(key) or []) if isinstance(item, dict)]


def explicit_location_hints(deal_data: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        loc
        for loc in location_dicts(deal_data, "locations")
        if loc.get("venue_name") or loc.get("address")
    ]


def same_outlet(row: DealBrandLocation, outlet: dict[str, Any]) -> bool:
    if outlet.get("place_id") and row.place_id:
        return str(row.place_id) == str(outlet["place_id"])
    return normalize_location_text(row.address) == normalize_location_text(
        outlet.get("address")
    ) and normalize_location_text(row.venue_name) == normalize_location_text(
        outlet.get("venue_name")
    )


def location_hint_matches(outlet: DealBrandLocation, hint: dict[str, Any]) -> bool:
    hint_place = hint.get("place_id")
    if hint_place and outlet.place_id and str(hint_place) == str(outlet.place_id):
        return True

    h_addr = normalize_location_text(hint.get("address"))
    h_name = normalize_location_text(hint.get("venue_name"))
    o_addr = normalize_location_text(outlet.address)
    o_name = normalize_location_text(outlet.venue_name)

    if h_addr and o_addr and (h_addr == o_addr or h_addr in o_addr or o_addr in h_addr):
        return True
    if h_name and o_name and (h_name == o_name or h_name in o_name or o_name in h_name):
        if not h_addr or not o_addr:
            return True
    return False
