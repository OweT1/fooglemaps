from geoalchemy2 import WKTElement


def build_point_wkt(lat: float | None, lng: float | None) -> WKTElement | None:
    if lat is None or lng is None:
        return None
    return WKTElement(f"POINT({lng} {lat})", srid=4326)
