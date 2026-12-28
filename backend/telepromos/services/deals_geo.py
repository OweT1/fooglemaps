from geoalchemy2 import Geometry, functions as geo_func
from sqlalchemy import cast, func, or_

from telepromos.models import Deal, DealLocation
from telepromos.schemas import GeoJSONFeature, GeoJSONGeometry
from commons.geocoder import (
    SUSPICIOUS_CENTER_LAT,
    SUSPICIOUS_CENTER_LNG,
    SUSPICIOUS_CENTER_TOLERANCE,
    _is_suspicious_centroid,
)

DEAL_LOCATION_GEOMETRY = cast(
    DealLocation.geom,
    Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
)

DEAL_LOCATION_NOT_SUSPICIOUS_CENTROID = or_(
    DEAL_LOCATION_GEOMETRY.is_(None),
    func.abs(geo_func.ST_Y(DEAL_LOCATION_GEOMETRY) - SUSPICIOUS_CENTER_LAT)
    >= SUSPICIOUS_CENTER_TOLERANCE,
    func.abs(geo_func.ST_X(DEAL_LOCATION_GEOMETRY) - SUSPICIOUS_CENTER_LNG)
    >= SUSPICIOUS_CENTER_TOLERANCE,
)

# Map feature = one location row joined to its deal.
DEAL_FEATURE_COLUMNS = (
    Deal.id.label("deal_id"),
    DealLocation.id.label("location_id"),
    Deal.title,
    DealLocation.venue_name.label("venue_name"),
    Deal.category,
    DealLocation.address.label("address"),
    geo_func.ST_Y(DEAL_LOCATION_GEOMETRY).label("lat"),
    geo_func.ST_X(DEAL_LOCATION_GEOMETRY).label("lng"),
    Deal.discount_text,
    Deal.pct_off,
    Deal.valid_from,
    Deal.valid_until,
    Deal.source_post_id,
    func.count(DealLocation.id).over(partition_by=Deal.id).label("location_count"),
)


def deal_feature_from_row(row, extra_properties: dict | None = None) -> GeoJSONFeature:
    geometry = (
        GeoJSONGeometry(coordinates=[float(row.lng), float(row.lat)])
        if row.lat is not None
        and row.lng is not None
        and not _is_suspicious_centroid(float(row.lat), float(row.lng))
        else None
    )
    raw_count = getattr(row, "location_count", None)
    location_count = int(raw_count) if raw_count is not None else 1
    display_address = "Multiple Locations" if location_count > 1 else row.address
    properties = {
        "id": str(row.deal_id),
        "deal_id": str(row.deal_id),
        "location_id": str(row.location_id) if row.location_id else None,
        "title": row.title,
        "venue_name": row.venue_name,
        "category": row.category or "others",
        "address": display_address,
        "location_address": row.address,
        "location_count": location_count,
        "discount_text": row.discount_text,
        "pct_off": row.pct_off,
        "valid_from": row.valid_from.isoformat() if row.valid_from else None,
        "valid_until": row.valid_until.isoformat() if row.valid_until else None,
        "source_post_id": str(row.source_post_id) if row.source_post_id else None,
    }
    if geometry is None:
        properties["address"] = row.address
        properties["location_address"] = row.address
        properties["location_count"] = 0
    if extra_properties:
        properties.update(extra_properties)
    return GeoJSONFeature(geometry=geometry, properties=properties)
