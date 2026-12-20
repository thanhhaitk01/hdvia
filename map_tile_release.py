"""Read a separately approved, checksum-pinned offline tile archive.
No network, no write access, no candidate fallback.
"""
import gzip
import hashlib
import json
import re
import sqlite3
import zlib
from functools import lru_cache
from contextlib import closing
from pathlib import Path
from map_release import feature_bounds, read_release_json, release_file_identity, valid_release_metadata

REVIEW_PATH="data/maps/releases/tiles-review.json"
ARCHIVE_PATH="data/maps/releases/approved-tiles.sqlite"
LEVELS=(5,8,11)
MAX_ARCHIVE=128*1024*1024
MAX_RAW=512*1024
MAX_COMPRESSED=128*1024
MAX_VIEW=512*1024
REVIEWS=("license_review","geographic_review","vietnam_sovereignty_review","desktop_mobile_review","tile_visual_review")

def _sha(value):
    return isinstance(value,str) and bool(re.fullmatch(r"[0-9a-f]{64}",value))

def _connect(path):
    return sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1",uri=True)

def _pack_identity(root):
    review = release_file_identity(root, REVIEW_PATH)
    archive = release_file_identity(root, ARCHIVE_PATH)
    return (review, archive) if review is not None and archive is not None else None


def _current_pack(root, expected_sha):
    identity = _pack_identity(root)
    if identity is None:
        return None
    result = _open_reviewed_pack(root,expected_sha,identity)
    return result if _pack_identity(root)==identity else None


def open_reviewed_pack(root, expected_sha):
    pack = _current_pack(root, expected_sha)
    return pack[:2] if pack is not None else None


def reviewed_tile_source_sha(root, expected_sha):
    """Return the validated source revision for route-to-map consistency."""
    pack = _current_pack(root, expected_sha)
    return pack[2] if pack is not None else None


@lru_cache(maxsize=2)
def _open_reviewed_pack(root,expected_sha,identity):
    if not _sha(expected_sha):
        return None
    try:
        review_path=Path(root)/REVIEW_PATH
        with review_path.open("rb") as f:
            raw=f.read(65537)
        if len(raw)>65536 or hashlib.sha256(raw).hexdigest()!=expected_sha:
            return None
        review=read_release_json(raw)
        if review.get("status")!="APPROVED_FOR_PUBLICATION" or not _sha(review.get("archive_sha256")):
            return None
        for gate in REVIEWS:
            entry=review.get("reviews",{}).get(gate,{})
            if (entry.get("status")!="PASS" or
                    not all(isinstance(entry.get(key),str) and entry[key].strip() for key in ("evidence","reviewer"))):
                return None
        path=(Path(root)/ARCHIVE_PATH).resolve()
        if not path.is_relative_to(Path(root).resolve()) or not 0<path.stat().st_size<=MAX_ARCHIVE:
            return None
        with path.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=review["archive_sha256"]:
                return None
        with closing(_connect(path)) as db:
            metadata=db.execute("SELECT key,value FROM metadata").fetchmany(33)
        meta={k:read_release_json(v) for k,v in metadata}
        source=meta.get("source_meta",{})
        if (meta.get("format")!="HDVIA_GEOJSON_TILE_PACK_V1" or meta.get("levels")!=list(LEVELS)
                or len(meta)!=len(metadata) or len(meta)>32 or not valid_release_metadata(source)
                or meta.get("status")!="PENDING_TILE_VISUAL_REVIEW"
                or meta.get("source_bundle_sha256")!=review.get("source_bundle_sha256")
                or not _sha(review.get("source_bundle_sha256"))):
            return None
        return (path, source, review["source_bundle_sha256"]) if _pack_identity(root) == identity else None
    except (OSError,ValueError,TypeError,AttributeError,RecursionError,sqlite3.Error):
        return None

def _decode(row,z,x,y,version):
    body,checksum,size=row
    if not isinstance(body,bytes) or len(body)>MAX_COMPRESSED or type(size) is not int or not 0<size<=MAX_RAW:
        raise ValueError("invalid tile size")
    import io
    with gzip.GzipFile(fileobj=io.BytesIO(body)) as f:
        raw=f.read(MAX_RAW+1)
    if len(raw)!=size or hashlib.sha256(raw).hexdigest()!=checksum:
        raise ValueError("invalid tile checksum")
    doc=read_release_json(raw)
    if (doc.get("type")!="FeatureCollection" or doc.get("tile")!=[z,x,y]
            or doc.get("hdvia",{}).get("status")!="PENDING_TILE_VISUAL_REVIEW"
            or doc.get("hdvia",{}).get("version")!=version
            or not isinstance(doc.get("features"),list)):
        raise ValueError("invalid tile metadata")
    for feature in doc["features"]:
        feature_bounds(feature)
    return doc["features"]

def read_tile_view(root,expected_sha,z,x0,y0,x1,y1):
    if z not in LEVELS or not all(type(v) is int for v in (z,x0,y0,x1,y1)):
        raise ValueError("unsupported tile level")
    n=2**z
    if not (0<=x0<=x1<n and 0<=y0<=y1<n and x1-x0<=5 and y1-y0<=5):
        raise ValueError("invalid tile extent")
    identity = _pack_identity(root)
    if identity is None:
        return None
    result = _read_tile_view(root,expected_sha,identity,z,x0,y0,x1,y1)
    return result if _pack_identity(root)==identity else None


@lru_cache(maxsize=32)
def _read_tile_view(root,expected_sha,identity,z,x0,y0,x1,y1):
    pack=_open_reviewed_pack(root,expected_sha,identity)
    if pack is None:
        return None
    path, source, _ = pack
    features=[]
    try:
        with closing(_connect(path)) as db:
            rows=db.execute("SELECT x,y,body,sha256,raw_bytes FROM tiles WHERE z=? AND x BETWEEN ? AND ? AND y BETWEEN ? AND ? ORDER BY x,y",(z,x0,x1,y0,y1))
            total=0
            for x,y,body,sha,size in rows:
                total+=size
                if total>MAX_VIEW:
                    raise OverflowError("tile view exceeds budget")
                features.extend(_decode((body,sha,size),z,x,y,source["version"]))
        raw=json.dumps({"type":"FeatureCollection","hdvia":source,"grid":[z,x0,y0,x1,y1],"features":features},
                       ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
        if len(raw)>MAX_VIEW:
            raise OverflowError("tile view exceeds budget")
        return raw
    except (OSError,ValueError,TypeError,AttributeError,RecursionError,sqlite3.Error,EOFError,zlib.error):
        return None
