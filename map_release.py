"""Fail-closed reader for a reviewed local map release. No network or candidate fallback."""
import hashlib
import json
import re
from functools import lru_cache
from math import isfinite, pi, log, tan, cos, radians
from pathlib import Path

MAX_BYTES = 2 * 1024 * 1024
RELEASE_PATH = "data/maps/releases/approved.geojson"

def release_file_identity(root, relative_path):
    """Bind caches to the existing reviewed file, not only its requested digest."""
    import stat
    try:
        base = Path(root).resolve()
        path = (base / relative_path).resolve(strict=True)
        if not path.is_relative_to(base):
            return None
        st = path.stat()
        if not stat.S_ISREG(st.st_mode):
            return None
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    except (OSError, RuntimeError, ValueError):
        return None


def read_reviewed_bundle(root, expected_sha):
    identity = release_file_identity(root, RELEASE_PATH)
    if identity is None:
        return None
    result = _read_reviewed_bundle(root, expected_sha, identity)
    return result[0] if result is not None and release_file_identity(root, RELEASE_PATH) == identity else None


@lru_cache(maxsize=2)
def _read_reviewed_bundle(root, expected_sha, identity):
    if not isinstance(expected_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
        return None
    try:
        path = Path(root) / RELEASE_PATH
        with path.open("rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != expected_sha:
            return None
        data = read_release_json(raw)
        meta = data.get("hdvia", {})
        if (data.get("type") != "FeatureCollection" or
                not valid_release_metadata(meta) or
                not isinstance(data.get("features"), list) or not data["features"]):
            return None
        rows = [(feature_bounds(feature), feature) for feature in data["features"]]
        return (raw, meta, rows) if release_file_identity(root, RELEASE_PATH) == identity else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        return None


def _unique_fields(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("Duplicate release field")
    return row


def _finite_number(value):
    number = float(value)
    if not isfinite(number):
        raise ValueError("Non-finite release number")
    return number


def read_release_json(raw):
    return json.loads(raw, object_pairs_hook=_unique_fields, parse_float=_finite_number,
                      parse_constant=_finite_number)


def valid_release_metadata(meta):
    if not isinstance(meta, dict) or meta.get("status") != "APPROVED_FOR_PUBLICATION":
        return False
    version, attributions = meta.get("version"), meta.get("attribution")
    return (isinstance(version, str) and bool(version.strip()) and
            isinstance(attributions, list) and bool(attributions) and
            all(isinstance(credit, dict) and
                all(isinstance(credit.get(key), str) and credit[key].strip() for key in ("license", "credit"))
                for credit in attributions))


# Viewport computations are cached in the server after checking release identity.
# Geometry is not edited or simplified at request time.
MAX_VIEW_BYTES = 512 * 1024
DETAIL_LAYERS = {"commune", "road", "rail", "place"}
GEOMETRY_DEPTH = {"Point": 0, "MultiPoint": 1, "LineString": 1, "MultiLineString": 2,
                  "Polygon": 2, "MultiPolygon": 3}


def _visible_at_zoom(feature, z):
    props = feature.get("properties", {})
    layer = props.get("layer")
    if z >= 8 or layer not in DETAIL_LAYERS:
        return True
    return (z >= 5 and layer == "place"
            and props.get("map_category") == "administrative_place"
            and props.get("kind") in ("province", "archipelago")
            and feature.get("geometry", {}).get("type") in ("Point", "MultiPoint"))

def _project(x, y):
    lat = radians(max(-85.05112878, min(85.05112878, y)))
    return (x + 180) / 360, (1 - log(tan(lat) + 1/cos(lat))/pi)/2

def _bounds(coords, depth):
    if not isinstance(coords, list) or not coords:
        raise ValueError("invalid coordinates")
    if depth == 0:
        if len(coords) < 2 or any(type(number) not in (int, float)
                                  or isinstance(number, float) and not isfinite(number) for number in coords):
            raise ValueError("invalid coordinates")
        x,y=coords[:2]
        if not (-180<=x<=180 and -85<=y<=85):
            raise ValueError("outside supported range")
        a,b=_project(x,y)
        return a,b,a,b
    bounds=[_bounds(c, depth - 1) for c in coords]
    return min(b[0] for b in bounds),min(b[1] for b in bounds),max(b[2] for b in bounds),max(b[3] for b in bounds)

def feature_bounds(feature):
    if not isinstance(feature, dict) or feature.get("type") != "Feature":
        raise ValueError("invalid feature")
    properties, geometry = feature.get("properties"), feature.get("geometry")
    if (not isinstance(properties, dict) or not isinstance(properties.get("layer"), str)
            or not isinstance(geometry, dict) or geometry.get("type") not in GEOMETRY_DEPTH):
        raise ValueError("invalid feature metadata")
    return _bounds(geometry.get("coordinates"), GEOMETRY_DEPTH[geometry["type"]])

def read_reviewed_view(root, expected_sha, z, x0, y0, x1, y1):
    if not all(type(v) is int for v in (z,x0,y0,x1,y1)) or not 0<=z<=12:
        raise ValueError("invalid grid")
    n=2**z
    if not (0<=x0<=x1<n and 0<=y0<=y1<n and x1-x0<=5 and y1-y0<=5):
        raise ValueError("invalid grid extent")
    identity=release_file_identity(root, RELEASE_PATH)
    if identity is None:
        return None
    result=_read_reviewed_view(root,expected_sha,identity,z,x0,y0,x1,y1)
    return result if release_file_identity(root, RELEASE_PATH)==identity else None


@lru_cache(maxsize=48)
def _read_reviewed_view(root, expected_sha, identity, z, x0, y0, x1, y1):
    n=2**z
    index=_read_reviewed_bundle(root,expected_sha,identity)
    if index is None:
        return None
    _,meta,rows=index
    a,b,c,d=x0/n,y0/n,(x1+1)/n,(y1+1)/n
    features=[f for (l,t,r,bt),f in rows if l<=c and r>=a and t<=d and bt>=b
              and _visible_at_zoom(f,z)]
    payload=json.dumps({"type":"FeatureCollection","hdvia":meta,"grid":[z,x0,y0,x1,y1],"features":features},
                       ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    if len(payload)>MAX_VIEW_BYTES:
        raise OverflowError("view exceeds byte budget")
    return payload


ROUTE_REVIEW_PATH = "data/maps/releases/approved_route_evidence.json"
MAX_ROUTE_REVIEW_BYTES = 256 * 1024


def route_geometry_sha256(geometry):
    """Fingerprint only the accepted GeoJSON LineString, preserving direction."""
    from geo_temporal_intelligence import validated_route_geometry

    clean = validated_route_geometry(geometry)
    if clean is None:
        return None
    return hashlib.sha256(json.dumps(clean, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


@lru_cache(maxsize=2)
def _read_route_review(root, pin, identity):
    if not isinstance(pin, str) or not re.fullmatch(r"[0-9a-f]{64}", pin):
        return None
    try:
        with (Path(root) / ROUTE_REVIEW_PATH).open("rb") as stream:
            raw = stream.read(MAX_ROUTE_REVIEW_BYTES + 1)
        if len(raw) > MAX_ROUTE_REVIEW_BYTES or hashlib.sha256(raw).hexdigest() != pin:
            return None
        document = read_release_json(raw)
        rows = document.get("routes")
        if (document.get("schema") == "hdvia-route-review-v1"
                and document.get("status") == "APPROVED_FOR_GUIDE_REFERENCE"
                and isinstance(rows, list) and 0 < len(rows) <= 500):
            return document
    except (OSError, ValueError, AttributeError, TypeError, RecursionError):
        return None
    return None


def _route_citation(value):
    from knowledge_claims import public_source_url

    if not isinstance(value, dict):
        return None
    fields = ("url", "license", "attribution")
    if not all(isinstance(value.get(key), str) and 0 < len(value[key].strip()) <= 500
               for key in fields) or not public_source_url(value["url"]):
        return None
    return {key: value[key] for key in fields}


def _route_crossings(record, boundary, travel_date):
    from datetime import date

    layer = record.get("admin_level")
    citation = _route_citation(record.get("crossing_source"))
    crossings = record.get("crossings")
    if (layer not in ("province", "commune") or not citation
            or record.get("coverage") != "REVIEWED_COMPLETE"
            or not isinstance(crossings, list) or not 0 < len(crossings) <= 200):
        return {}
    try:
        starts = date.fromisoformat(record["boundary_valid_from"])
        last = date.fromisoformat(record["boundary_valid_through"])
        if not starts <= travel_date <= last:
            return {}
        document = json.loads(boundary)
        credits = [credit for credit in document["hdvia"]["attribution"] if isinstance(credit, dict)
                   and credit.get("layer") == layer]
        expected = {"url": credits[0].get("source_url"), "license": credits[0].get("license"),
                    "attribution": credits[0].get("credit")} if len(credits) == 1 else None
        if citation != expected:
            return {}
        admin = {}
        for feature in document["features"]:
            props = feature.get("properties", {})
            if props.get("layer") != layer or feature.get("geometry", {}).get("type") not in ("Polygon", "MultiPolygon"):
                continue
            code, name = props.get("code"), props.get("name")
            if not isinstance(code, str) or not code.strip() or code in admin:
                return {}
            admin[code] = name
        if any(not isinstance(code, str) or not isinstance(admin.get(code), str)
               or not admin[code].strip() for code in crossings):
            return {}
    except (ValueError, KeyError, TypeError, AttributeError):
        return {}
    return {"admin_level": layer, "crossing_source": citation,
            "crossings": [{"code": code, "name": admin[code]} for code in crossings]}


def _route_notices(record, today, travel_date, now):
    from datetime import datetime, timedelta

    rows = record.get("notices", [])
    if today != travel_date or not isinstance(rows, list) or len(rows) > 12:
        return []
    notices = []
    for notice in rows:
        if not isinstance(notice, dict):
            continue
        kind, detail = notice.get("kind"), notice.get("detail")
        citation = _route_citation(notice.get("source"))
        if (notice.get("status") != "REVIEWED" or kind not in ("congestion", "single_access", "vehicle_restriction")
                or not isinstance(detail, str) or not 0 < len(detail.strip()) <= 280 or not citation):
            continue
        try:
            issued = datetime.fromisoformat(notice["issued_at"])
            expires = datetime.fromisoformat(notice["valid_until"])
            if (issued.utcoffset() is None or expires.utcoffset() is None
                    or not issued <= now < expires
                    or (kind == "congestion" and expires - issued > timedelta(minutes=30))):
                continue
        except (ValueError, KeyError, TypeError, OverflowError):
            continue
        notices.append({"kind": kind, "detail": detail, "source": citation,
                        "issued_at": issued.isoformat(), "valid_until": expires.isoformat()})
    return notices


def reviewed_route_context(root, boundary_sha, review_sha, geometry, origin, destination,
                           *, tile_review_sha=None, travel_date=None, now=None):
    """Read independent operator-reviewed evidence for one exact road leg.

    A display bundle or a calculated polygon intersection alone grants no
    route claim. The reviewed sidecar pins the approved boundary revision,
    oriented geometry and both resolved endpoint identities. No live calls.
    """
    from datetime import date, datetime, timezone
    from zoneinfo import ZoneInfo
    from geo_temporal_intelligence import geometry_matches_endpoints

    if not review_sha or not boundary_sha or not isinstance(origin, dict) or not isinstance(destination, dict):
        return {}
    endpoint_ids = [origin.get("entity_id"), destination.get("entity_id")]
    if not all(isinstance(key, str) and key.strip() for key in endpoint_ids):
        return {}
    if any(point.get("resolution_status") in ("UNRESOLVED", "AMBIGUOUS") for point in (origin, destination)):
        return {}
    if not geometry_matches_endpoints(geometry, origin, destination):
        return {}
    try:
        day = date.fromisoformat(travel_date)
        if day.isoformat() != travel_date:
            return {}
    except (ValueError, TypeError):
        return {}
    now = datetime.now(timezone.utc) if now is None else now
    if now.utcoffset() is None:
        return {}
    boundary_id = release_file_identity(root, RELEASE_PATH)
    review_id = release_file_identity(root, ROUTE_REVIEW_PATH)
    if boundary_id is None or review_id is None:
        return {}
    document = _read_route_review(root, review_sha, review_id)
    route_sha = route_geometry_sha256(geometry)
    if not document or not route_sha or document.get("boundary_sha256") != boundary_sha:
        return {}
    matches = [record for record in document["routes"] if isinstance(record, dict)
               and record.get("geometry_sha256") == route_sha and record.get("endpoint_ids") == endpoint_ids]
    if len(matches) != 1 or matches[0].get("status") != "REVIEWED_FOR_GUIDE_REFERENCE":
        return {}
    boundary = read_reviewed_bundle(root, boundary_sha)
    if boundary is None:
        return {}
    if tile_review_sha:
        from map_tile_release import reviewed_tile_source_sha
        if reviewed_tile_source_sha(root, tile_review_sha) != boundary_sha:
            return {}
    record = matches[0]
    crossings = _route_crossings(record, boundary, day)
    notices = _route_notices(record, now.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).date(), day, now)
    if (not crossings and not notices
            or release_file_identity(root, RELEASE_PATH) != boundary_id
            or release_file_identity(root, ROUTE_REVIEW_PATH) != review_id):
        return {}
    return {"route_sha256": route_sha, "boundary_sha256": boundary_sha, "notices": notices, **crossings}
