"""Field outlines: validation, area and parsing of the land register's WKT.

An outline is a list of [latitude, longitude] points (WGS 84), the first point not
repeated at the end. The area uses the same spherical formula as the map in the
browser (core/static/core/field-map.js), so both show the same number.
"""

import math
import re
from decimal import ROUND_HALF_UP, Decimal

EARTH_RADIUS_M = 6378137.0
MIN_POINTS = 3
# Cadastral parcels can have many vertices; longer outlines are thinned out.
MAX_POINTS = 1000
POINT_PLACES = 7

_NUMBER_PAIR_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")


def clean_outline(points):
    """Validated outline as a list of [lat, lng] floats; raises ValueError."""
    if not isinstance(points, list):
        raise ValueError("an outline is a list of points")
    cleaned = []
    for point in points:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError("a point is a [latitude, longitude] pair")
        if any(isinstance(value, bool) for value in point):
            raise ValueError("a coordinate is a number")
        lat, lng = (float(value) for value in point)
        if not (math.isfinite(lat) and math.isfinite(lng)) or abs(lat) > 90 or abs(lng) > 180:
            raise ValueError("a point is out of range")
        cleaned.append([round(lat, POINT_PLACES), round(lng, POINT_PLACES)])
    if len(cleaned) > 1 and cleaned[0] == cleaned[-1]:
        cleaned.pop()
    if len(cleaned) < MIN_POINTS:
        raise ValueError("an outline needs at least three points")
    if len(cleaned) > MAX_POINTS:
        step = math.ceil(len(cleaned) / MAX_POINTS)
        cleaned = cleaned[::step]
    if area_m2(cleaned) <= 0:
        raise ValueError("an outline must enclose an area")
    return cleaned


def area_m2(points):
    """Area of the outline in square metres (spherical polygon, like Leaflet.draw)."""
    total = 0.0
    count = len(points)
    for index in range(count):
        lat1, lng1 = points[index]
        lat2, lng2 = points[(index + 1) % count]
        total += math.radians(lng2 - lng1) * (
            2 + math.sin(math.radians(lat1)) + math.sin(math.radians(lat2))
        )
    return abs(total * EARTH_RADIUS_M * EARTH_RADIUS_M / 2.0)


def area_ha(points):
    """Area in hectares, rounded to 0.01 ha like Field.area_ha."""
    return Decimal(str(area_m2(points) / 10000)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


def outline_from_wkt(wkt):
    """Outer ring of the first polygon in a WKT (optionally with "SRID=...;").

    ULDK answers with longitude first for EPSG:4326 ("21.01 52.23"). In Poland
    longitude (14-24.5) is always smaller than latitude (49-55), which tells the
    order apart if a service answers the other way round.
    """
    text = (wkt or "").split(";", 1)[-1].strip()
    start = text.find("((")
    if start == -1:
        raise ValueError("no polygon in the WKT")
    ring_end = text.find(")", start)
    ring = text[start + 2:ring_end if ring_end != -1 else len(text)].lstrip("(")
    pairs = [(float(x), float(y)) for x, y in _NUMBER_PAIR_RE.findall(ring)]
    if not pairs:
        raise ValueError("an empty polygon")
    first_x, first_y = pairs[0]
    longitude_first = first_x < first_y
    points = [[y, x] if longitude_first else [x, y] for x, y in pairs]
    return clean_outline(points)
