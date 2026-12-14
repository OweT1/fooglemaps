from geoalchemy2 import Geometry, functions as geo_func
from sqlalchemy import cast

from telepromos.models import Deal
from telepromos.schemas import GeoJSONFeature, GeoJSONGeometry

DEAL_GEOMETRY = cast(
    Deal.geom,
    Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
)

DEAL_FEATURE_COLUMNS = (
    Deal.id,
    Deal.title,
    Deal.venue_name,
    Deal.category,
    Deal.address,
    geo_func.ST_Y(DEAL_GEOMETRY).label("lat"),
    geo_func.ST_X(DEAL_GEOMETRY).label("lng"),
    Deal.discount_text,
    Deal.pct_off,
    Deal.valid_from,
    Deal.valid_until,
    Deal.source_post_id,
)


def deal_feature_from_row(row, extra_properties: dict | None = None) -> GeoJSONFeature:
    geometry = (
        GeoJSONGeometry(coordinates=[float(row.lng), float(row.lat)])
        if row.lat is not None and row.lng is not None
        else None
    )
    properties = {
        "id": str(row.id),
        "title": row.title,
        "venue_name": row.venue_name,
        "category": row.category or "others",
        "address": row.address,
        "discount_text": row.discount_text,
        "pct_off": row.pct_off,
        "valid_from": row.valid_from.isoformat() if row.valid_from else None,
        "valid_until": row.valid_until.isoformat() if row.valid_until else None,
        "source_post_id": str(row.source_post_id) if row.source_post_id else None,
    }
    if extra_properties:
        properties.update(extra_properties)
    return GeoJSONFeature(geometry=geometry, properties=properties)
