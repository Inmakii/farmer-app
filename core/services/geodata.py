"""Locality and cadastral parcel lookups for the field form.

Sources (both free, no registration needed):

* Adresy.app (https://adresy.app) – localities from the national register PRG and
  a place search that only centres the map (an exact field address is not stored).
  Without an API key the limit is 20 requests per minute per IP; ADRESY_API_KEY
  raises it.
* ULDK by GUGiK (https://uldk.gugik.gov.pl) – cadastral regions (obręby) and
  parcels, also the parcel under a point clicked on the map, with its outline.

Every call has a short timeout and the results are cached. A failure raises
GeoServiceError, so the form can fall back to manual input.
"""

import hashlib
import json
import re
from decimal import ROUND_HALF_UP, Decimal
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache

from . import geometry

ADRESY_URL = "https://api.adresy.app/api/v1/"
ULDK_URL = "https://uldk.gugik.gov.pl/"
TIMEOUT_SECONDS = 6
CACHE_SECONDS = 24 * 60 * 60
USER_AGENT = "FarmerApp/1.0"

# Full parcel identifier, e.g. 040306_2.0008.100/1 (TERYT unit _ type . region . number).
PARCEL_ID_RE = re.compile(r"^\d{6}_\d\.\d{4}(\.AR_\d+)?\.[0-9A-Za-z/]+$")
PARCEL_NUMBER_RE = re.compile(r"^[0-9]+(/[0-9]+)?[A-Za-z]?$")
SYM_RE = re.compile(r"^\d{7}$")
COORD_PLACES = Decimal("0.000001")


class GeoServiceError(Exception):
    """The external service did not answer or answered with something unexpected."""


def _fetch(url, params, *, headers=None):
    key = "geodata:" + hashlib.sha256(
        (url + "?" + urlencode(sorted(params.items()))).encode()
    ).hexdigest()
    cached = cache.get(key)
    if cached is not None:
        return cached
    request = Request(
        url + "?" + urlencode(params),
        headers={"User-Agent": USER_AGENT, **(headers or {})},
    )
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 (fixed https URLs)
            body = response.read().decode("utf-8")
    except (URLError, TimeoutError, OSError, UnicodeDecodeError) as error:
        raise GeoServiceError(str(error)) from error
    cache.set(key, body, CACHE_SECONDS)
    return body


def _adresy(path, params):
    headers = {}
    api_key = getattr(settings, "ADRESY_API_KEY", "")
    if api_key:
        headers["X-API-Key"] = api_key
    body = _fetch(ADRESY_URL + path, params, headers=headers)
    try:
        return json.loads(body)
    except ValueError as error:
        raise GeoServiceError("invalid JSON from adresy.app") from error


def _uldk(request_name, identifier, result, **extra):
    params = {"request": request_name, "result": result, **extra}
    if identifier is not None:
        params["id"] = identifier
    body = _fetch(ULDK_URL, params)
    lines = [line for line in body.splitlines() if line.strip()]
    if not lines:
        raise GeoServiceError("empty answer from ULDK")
    status = lines[0].strip()
    if status.startswith("-1"):
        return []  # "-1 brak wyników": nothing found
    if status != "0":
        raise GeoServiceError(f"ULDK error: {status[:100]}")
    return [line.split("|") for line in lines[1:]]


def _coord(value):
    return Decimal(str(value)).quantize(COORD_PLACES, rounding=ROUND_HALF_UP)


# Addresses -------------------------------------------------------------------


def search_localities(query):
    """Localities whose name starts with the query, with their gmina and voivodeship."""
    query = (query or "").strip()
    if len(query) < 2:
        return []
    data = _adresy("miejscowosci", {"q": query[:100]})
    if not isinstance(data, list):
        raise GeoServiceError("unexpected localities answer")
    return [
        {
            "sym": item.get("sym", ""),
            "name": item.get("nazwa", ""),
            "commune": item.get("gmina", ""),
            "county": item.get("powiat", ""),
            "voivodeship": (item.get("wojewodztwo") or "").lower(),
            "label": item.get("label", ""),
        }
        for item in data[:15]
        if SYM_RE.match(str(item.get("sym", "")))
    ]


def search_place(text):
    """A point to centre the field map on, for a place name or a locality.

    A low-confidence match is accepted too: the map only moves there and the user
    still clicks the exact place of the field. Nothing found here is stored.
    Returns [] or a one-item list with the coordinates, a label and a zoom level.
    """
    text = (text or "").strip()
    if len(text) < 3:
        return []
    data = _adresy("match", {"q": text[:255]})
    results = data.get("results") if isinstance(data, dict) else None
    if not results:
        return []
    first = results[0]
    match = first.get("match") or {}
    if first.get("status") not in ("matched", "low_confidence") or match.get("lat") is None:
        return []
    street = " ".join(
        part for part in (match.get("ulica_norm"), match.get("nr_budynku")) if part
    )
    parts = []
    for part in (street, match.get("miejscowosc"), match.get("gmina")):
        if part and part not in parts:
            parts.append(part)
    label = ", ".join(parts)
    return [{
        "latitude": str(_coord(match["lat"])),
        "longitude": str(_coord(match["lon"])),
        "label": label or text,
        "zoom": 17 if match.get("nr_budynku") else 14,
    }]


# Parcels ---------------------------------------------------------------------


def find_region(name, commune=""):
    """Cadastral region (obręb) id for a locality name, e.g. Niemcz -> 040306_2.0008.

    ULDK searches by the exact region name. When several regions share the name,
    the commune (gmina) chooses between them; without a single match, None.
    """
    name = (name or "").strip()
    if not name:
        return None
    rows = _uldk("GetRegionByNameOrId", name[:100], "id,region,commune,county,voivodeship")
    matches = [row for row in rows if len(row) >= 3]
    if commune:
        matches = [row for row in matches if row[2].strip().lower() == commune.strip().lower()]
    return matches[0][0].strip() if len(matches) == 1 else None


def get_parcel(parcel_id):
    """Parcel data and the centre of its bounding box, or None when it does not exist."""
    parcel_id = (parcel_id or "").strip()
    if not PARCEL_ID_RE.match(parcel_id):
        return None
    rows = _uldk(
        "GetParcelById", parcel_id,
        "id,voivodeship,county,commune,region,parcel,geom_extent", srid="4326",
    )
    if not rows or len(rows[0]) < 7:
        return None
    row = rows[0]
    try:
        x1, y1, x2, y2 = (Decimal(part) for part in row[6].split(","))
    except (ValueError, ArithmeticError) as error:
        raise GeoServiceError("unexpected parcel extent") from error
    return {
        "id": row[0].strip(),
        "voivodeship": row[1],
        "county": row[2],
        "commune": row[3],
        "region": row[4],
        "number": row[5],
        "latitude": _coord((y1 + y2) / 2),
        "longitude": _coord((x1 + x2) / 2),
    }


# Poland with a margin; ULDK only knows Polish parcels.
POLAND_BOUNDS = {"lat": (48.9, 55.0), "lng": (14.0, 24.2)}


def get_parcel_at(latitude, longitude):
    """The cadastral parcel under a point on the map, with its outline and area.

    Returns None outside Poland or where there is no parcel (e.g. a road gap).
    """
    lat_min, lat_max = POLAND_BOUNDS["lat"]
    lng_min, lng_max = POLAND_BOUNDS["lng"]
    if not (lat_min <= latitude <= lat_max and lng_min <= longitude <= lng_max):
        return None
    rows = _uldk(
        "GetParcelByXY", None, "id,geom_wkt", srid="4326",
        xy=f"{longitude:.7f},{latitude:.7f},4326",
    )
    if not rows or len(rows[0]) < 2:
        return None
    try:
        outline = geometry.outline_from_wkt(rows[0][1])
    except ValueError as error:
        raise GeoServiceError("unexpected parcel outline") from error
    return {
        "id": rows[0][0].strip(),
        "outline": outline,
        "area_ha": str(geometry.area_ha(outline)),
    }
