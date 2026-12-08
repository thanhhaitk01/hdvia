"""Fail-closed reader for a reviewed local map release. No network or candidate fallback."""
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

MAX_BYTES = 2 * 1024 * 1024
RELEASE_PATH = "data/maps/releases/approved.geojson"

@lru_cache(maxsize=2)
def read_reviewed_bundle(root, expected_sha):
    if not isinstance(expected_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
        return None
    try:
        path = Path(root) / RELEASE_PATH
        with path.open("rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != expected_sha:
            return None
        data = json.loads(raw)
        meta = data.get("hdvia", {})
        if (data.get("type") != "FeatureCollection" or
                meta.get("status") != "APPROVED_FOR_PUBLICATION" or
                not meta.get("version") or not meta.get("attribution") or
                not isinstance(data.get("features"), list) or not data["features"]):
            return None
        return raw
    except (OSError, ValueError, TypeError, AttributeError):
        return None


# Viewport grid requests are deterministic and cacheable across users.
# Geometry is not edited or simplified at request time.
from math import isfinite, pi, log, tan, cos, radians

MAX_VIEW_BYTES = 512 * 1024
DETAIL_LAYERS = {"commune", "road", "rail", "place"}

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

def _bounds(coords):
    if not isinstance(coords, (list, tuple)) or not coords:
        raise ValueError("invalid coordinates")
    if isinstance(coords[0], (float, int)):
        if len(coords)<2 or any(isinstance(n,bool) or not isinstance(n,(int,float)) or not isfinite(n) for n in coords[:2]):
            raise ValueError("invalid coordinates")
        x,y=coords[:2]
        if not (-180<=x<=180 and -85<=y<=85):
            raise ValueError("outside supported range")
        a,b=_project(x,y)
        return a,b,a,b
    bounds=[_bounds(c) for c in coords]
    return min(b[0] for b in bounds),min(b[1] for b in bounds),max(b[2] for b in bounds),max(b[3] for b in bounds)

@lru_cache(maxsize=2)
def _reviewed_index(root, expected_sha):
    raw=read_reviewed_bundle(root,expected_sha)
    if raw is None:
        return None
    try:
        doc=json.loads(raw)
        rows=[(_bounds(f["geometry"]["coordinates"]),f) for f in doc["features"]]
        return doc["hdvia"],rows
    except (ValueError,KeyError,TypeError,IndexError,OverflowError):
        return None

@lru_cache(maxsize=48)
def read_reviewed_view(root, expected_sha, z, x0, y0, x1, y1):
    if not all(type(v) is int for v in (z,x0,y0,x1,y1)) or not 0<=z<=12:
        raise ValueError("invalid grid")
    n=2**z
    if not (0<=x0<=x1<n and 0<=y0<=y1<n and x1-x0<=5 and y1-y0<=5):
        raise ValueError("invalid grid extent")
    index=_reviewed_index(root,expected_sha)
    if index is None:
        return None
    meta,rows=index
    a,b,c,d=x0/n,y0/n,(x1+1)/n,(y1+1)/n
    features=[f for (l,t,r,bt),f in rows if l<=c and r>=a and t<=d and bt>=b
              and _visible_at_zoom(f,z)]
    payload=json.dumps({"type":"FeatureCollection","hdvia":meta,"grid":[z,x0,y0,x1,y1],"features":features},
                       ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    if len(payload)>MAX_VIEW_BYTES:
        raise OverflowError("view exceeds byte budget")
    return payload
