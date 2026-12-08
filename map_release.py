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
