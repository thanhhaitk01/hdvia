"""Acquire published open GeoJSON into CI quarantine only; never serve or approve it."""
import hashlib
import json
import time
from collections import Counter
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import urlparse
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "qa" / "map-boundary-candidates"
BASE = "https://tinhthanhpho.com/data/"
MAX_FILE = 24 * 1024 * 1024
MAX_TOTAL = 128 * 1024 * 1024
SOURCE_LICENSE = "https://creativecommons.org/licenses/by/4.0/"
SOURCE_TERMS = "https://tinhthanhpho.com/en/dieu-khoan"

def get_file(name, remaining):
    url = BASE + name
    limit = min(MAX_FILE, remaining)
    if limit <= 0:
        raise ValueError("aggregate byte budget reached")
    with urlopen(Request(url, headers={"User-Agent": "HDVIA geographic data review/1.0", "Accept": "application/geo+json, application/json"}), timeout=20) as response:
        if urlparse(response.geturl()).hostname != "tinhthanhpho.com":
            raise ValueError("unexpected redirect host")
        blob = response.read(limit + 1)
    if len(blob) > limit:
        raise ValueError("download exceeded byte budget")
    return blob

def inspect(blob, expected):
    data = json.loads(blob)
    if data.get("type") != "FeatureCollection" or not isinstance(data.get("features"), list):
        raise ValueError("expected GeoJSON FeatureCollection")
    features = data["features"]
    keys = Counter()
    bad = Counter()
    for feature in features:
        props = feature.get("properties") or {}
        keys.update(props.keys())
        geo = feature.get("geometry") or {}
        if geo.get("type") not in {"Polygon", "MultiPolygon"}:
            bad["non_polygon"] += 1
            continue
        try:
            geom = shape(geo)
            if geom.is_empty or not geom.is_valid:
                bad["invalid_or_empty"] += 1
                continue
            x0,y0,x1,y1 = geom.bounds
            if not (95 <= x0 <= x1 <= 120 and 5 <= y0 <= y1 <= 26):
                bad["unexpected_extent"] += 1
        except Exception:
            bad["unparseable"] += 1
    if len(features) != expected:
        bad["count_mismatch"] += 1
    return {"feature_count": len(features), "expected_count": expected,
            "property_keys": dict(keys), "issues": dict(bad),
            "structurally_valid": not bad}

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    index = json.loads((ROOT / "data/maps/admin-index-v1.candidate.json").read_text())
    requests = [("provinces.geojson", 34)]
    requests += [(f"wards-{p['code']}.geojson", p["commune_count"]) for p in index["provinces"]]
    report = {"status": "PENDING_LICENSE_AND_GEOGRAPHIC_REVIEW", "source": BASE,
              "license_claim": SOURCE_LICENSE, "source_terms": SOURCE_TERMS,
              "attribution": "tinhthanhpho.com; original third-party rights must be verified",
              "public_display": False, "files": [], "total_bytes": 0}
    for name, expected in requests:
        row = {"file": name, "expected_count": expected}
        try:
            blob = get_file(name, MAX_TOTAL - report["total_bytes"])
            report["total_bytes"] += len(blob)
            row.update(bytes=len(blob), sha256=hashlib.sha256(blob).hexdigest())
            row.update(inspect(blob, expected))
            # Preserve original bytes, not an automatically repaired boundary.
            (OUT / (name + ".candidate")).write_bytes(blob)
        except Exception as exc:
            row["error"] = str(exc)[:300]
        report["files"].append(row)
        (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(row, ensure_ascii=False), flush=True)
        time.sleep(0.5)
    passed = sum(r.get("structurally_valid", False) for r in report["files"])
    print(f"STRUCTURAL_PASS={passed}/{len(requests)}; PUBLIC_DISPLAY=FALSE")
    if passed != len(requests):
        raise SystemExit(1)

if __name__ == "__main__":
    main()
