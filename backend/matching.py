from math import asin, cos, radians, sin, sqrt


def distance_m(lng1: float, lat1: float, lng2: float, lat2: float) -> float:
    """Great-circle distance in metres. Inputs are (longitude, latitude)."""
    a = sin(radians(lat2 - lat1) / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lng2 - lng1) / 2) ** 2
    return 2 * 6371000 * asin(min(1.0, sqrt(a)))


def edge_distance_m(query_lng, query_lat, item_lng, item_lat, item_radius):
    """Distance from a query point to the edge of a public found-location area."""
    return max(0.0, distance_m(query_lng, query_lat, item_lng, item_lat) - (item_radius or 0))
