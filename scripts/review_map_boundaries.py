"""Acquire published open GeoJSON into CI quarantine only; never serve or approve it."""
import hashlib
import json
import time
from collections import Counter
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlparse
from shapely import make_valid
from shapely.geometry import shape, mapping
from shapely.validation import explain_validity
import unicodedata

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

def normalize_name(value):
    value = unicodedata.normalize("NFC", str(value or "")).casefold().strip()
    for prefix in ("thành phố ", "tỉnh ", "phường ", "xã ", "đặc khu "):
        if value.startswith(prefix):
            return value[len(prefix):].strip()
    return value

def normalize_code(value, width):
    value = str(value or "").strip()
    return value.zfill(width) if value.isascii() and value.isdigit() and len(value) <= width else ""

def regional_extent(geom):
    if geom.is_empty:
        return False
    x0,y0,x1,y1 = geom.bounds
    return 95 <= x0 <= x1 <= 120 and 5 <= y0 <= y1 <= 26

def propose_repair(geom):
    # Preserve originals; neither repair path establishes a legal boundary.
    if geom.is_empty or geom.area <= 0:
        return None, "empty_or_zero_area"
    try:
        fixed = make_valid(geom)
        method = "shapely.make_valid(linework)"
        collapsed = fixed.geom_type not in {"Polygon", "MultiPolygon"}
        if collapsed:
            # A separate structure-based proposal may eliminate collapsed
            # zero-area components. Never silently replace source geometry.
            fixed = make_valid(geom, method="structure", keep_collapsed=False)
            method = "shapely.make_valid(structure, keep_collapsed=False)"
        if fixed.geom_type not in {"Polygon", "MultiPolygon"}:
            return None, "non_polygon_repair"
        if not fixed.is_valid or not regional_extent(fixed):
            return None, "invalid_repair"
        delta = abs(fixed.area - geom.area) / geom.area
        if delta > 0.005:
            return None, "area_change_above_0.5_percent"
        displacement = geom.boundary.hausdorff_distance(fixed.boundary)
        if not 0 <= displacement <= 0.0001:
            return None, "boundary_displacement_above_0.0001_degrees"
        return fixed, {"area_change_ratio": delta, "boundary_hausdorff_degrees": displacement,
                       "method": method, "collapsed_components_possible": collapsed,
                       "manual_review_required": True}
    except Exception:
        return None, "repair_failed"

def inspect(blob, expected, reference, width, aliases=None):
    data = json.loads(blob)
    if data.get("type") != "FeatureCollection" or not isinstance(data.get("features"), list):
        raise ValueError("expected GeoJSON FeatureCollection")
    features = data["features"]
    keys, bad, codes = Counter(), Counter(), Counter()
    issues, repairs, name_variants = [], [], []
    aliases = aliases or {}
    clean = 0
    for feature in features:
        props = feature.get("properties") or {}
        keys.update(props.keys())
        code = normalize_code(props.get("code"), width)
        name = str(props.get("name") or "")
        record = {"code": code, "name": name}
        codes[code] += 1
        exact = code in reference and normalize_name(name) == normalize_name(reference.get(code))
        alias = code in reference and (name, reference[code]) in aliases.get(code, set())
        if alias and not exact:
            name_variants.append({**record, "reference_name": reference[code], "status": "RECORDED_SPELLING_VARIANT"})
        if not exact and not alias:
            bad["code_or_name_mismatch"] += 1
            issues.append({**record, "issue": "code_or_name_mismatch", "expected_name": reference.get(code)})
        geo = feature.get("geometry") or {}
        if geo.get("type") not in {"Polygon", "MultiPolygon"}:
            bad["non_polygon"] += 1
            issues.append({**record, "issue": "non_polygon"})
            continue
        try:
            geom = shape(geo)
            if geom.is_empty or not geom.is_valid:
                bad["invalid_or_empty"] += 1
                fixed, repair_info = propose_repair(geom)
                issues.append({**record, "issue": "invalid_or_empty", "reason": explain_validity(geom), "proposal": repair_info})
                if fixed is not None and (exact or alias):
                    repairs.append({"type": "Feature", "properties": {**record, "status": "PENDING_MANUAL_REVIEW", **repair_info}, "geometry": mapping(fixed)})
                continue
            if not regional_extent(geom):
                bad["unexpected_extent"] += 1
                issues.append({**record, "issue": "unexpected_extent"})
                continue
            clean += 1
        except Exception as exc:
            bad["unparseable"] += 1
            issues.append({**record, "issue": "unparseable", "reason": str(exc)[:200]})
    missing = sorted(set(reference) - set(codes))
    duplicates = sorted(code for code, count in codes.items() if count > 1)
    unexpected = sorted(set(codes) - set(reference))
    if missing: bad["missing_codes"] = len(missing)
    if duplicates: bad["duplicate_codes"] = len(duplicates)
    if unexpected: bad["unexpected_codes"] = len(unexpected)
    if len(features) != expected:
        bad["count_mismatch"] += 1
    return ({"feature_count": len(features), "expected_count": expected,
             "property_keys": dict(keys), "issues": dict(bad),
             "issue_details": issues, "recorded_name_variants": name_variants, "missing_codes": missing, "duplicate_codes": duplicates,
             "unexpected_codes": unexpected, "valid_geometry_count": clean,
             "repair_candidate_count": len(repairs),
             "structurally_valid": not bad}, repairs)

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    index = json.loads((ROOT / "data/maps/admin-index-v1.candidate.json").read_text())
    prior = json.loads((ROOT / "data/maps/boundary-review-20261208.json").read_text())
    alias_by_file = {}
    for entry in prior["name_variants"]:
        alias_by_file.setdefault(entry["file"], {}).setdefault(entry["code"], set()).add((entry["source_name"], entry["reference_name"]))
    provinces = {p["code"]: p["name"] for p in index["provinces"]}
    communes = {p["code"]: {} for p in index["provinces"]}
    for c in index["communes"]:
        communes[c["province_code"]][c["code"]] = c["name"]
    requests = [("provinces.geojson", 34, provinces, 2)]
    requests += [(f"wards-{p['code']}.geojson", p["commune_count"], communes[p["code"]], 5) for p in index["provinces"]]
    report = {"status": "PENDING_LICENSE_AND_GEOGRAPHIC_REVIEW", "source": BASE,
              "license_claim": SOURCE_LICENSE, "source_terms": SOURCE_TERMS,
              "attribution": "tinhthanhpho.com; original third-party rights must be verified",
              "public_display": False, "files": [], "total_bytes": 0}
    for name, expected, reference, width in requests:
        row = {"file": name, "expected_count": expected}
        try:
            blob = get_file(name, MAX_TOTAL - report["total_bytes"])
            report["total_bytes"] += len(blob)
            row.update(bytes=len(blob), sha256=hashlib.sha256(blob).hexdigest())
            # Keep the original and any derived repair proposals separately.
            (OUT / (name + ".candidate")).write_bytes(blob)
            result, repairs = inspect(blob, expected, reference, width, alias_by_file.get(name))
            row.update(result)
            if repairs:
                proposal = {"type": "FeatureCollection", "hdvia": {"status": "PENDING_MANUAL_REVIEW", "source_sha256": row["sha256"], "public_display": False}, "features": repairs}
                (OUT / (name + ".repair-proposals.geojson")).write_text(json.dumps(proposal, ensure_ascii=False), encoding="utf-8")
        except Exception as exc:
            row["error"] = str(exc)[:300]
        report["files"].append(row)
        (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(row, ensure_ascii=False), flush=True)
        time.sleep(0.5)
    passed = sum(r.get("structurally_valid", False) for r in report["files"])
    valid_count = sum(r.get("valid_geometry_count", 0) for r in report["files"])
    repair_count = sum(r.get("repair_candidate_count", 0) for r in report["files"])
    print(f"STRUCTURAL_PASS={passed}/{len(requests)}; VALID_GEOMETRIES={valid_count}; REPAIR_CANDIDATES={repair_count}; PUBLIC_DISPLAY=FALSE")
    if passed != len(requests):
        raise SystemExit(1)

if __name__ == "__main__":
    main()
