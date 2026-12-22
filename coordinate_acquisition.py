"""HDVIA 2.0 automatic coordinate acquisition and place geolocation.

Discover missing coordinates from the canonical destination/knowledge/learning
warehouses, resolve them through open geocoders, validate the result, and persist
an additive coordinate index. Curated coordinates are never overwritten unless
HDVIA_COORDINATE_REFRESH_CURATED=1 is explicitly set.
"""
from __future__ import annotations

import json, os, re, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from public_apis import production_provider_hold

ROOT = Path(__file__).resolve().parent
WAREHOUSE = ROOT / "data" / "warehouse"
INDEX = WAREHOUSE / "coordinate_index.json"
USER_AGENT = os.getenv("HDVIA_INGEST_USER_AGENT", "HDVIA-CoordinateAcquisition/2.0 (+https://hdvia.vn)")
TIMEOUT = float(os.getenv("HDVIA_OPEN_API_TIMEOUT", "8"))
MAX_TARGETS = max(1, int(os.getenv("HDVIA_COORDINATE_MAX_TARGETS", "60")))
NOMINATIM_MIN_INTERVAL_SECONDS = max(1.0, float(os.getenv("HDVIA_NOMINATIM_MIN_INTERVAL_SECONDS", "1.0")))
REFRESH_CURATED = os.getenv("HDVIA_COORDINATE_REFRESH_CURATED", "0").lower() in {"1", "true", "yes", "on"}


def _load(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().casefold())


def _valid(lat: Any, lon: Any) -> bool:
    try:
        lat, lon = float(lat), float(lon)
        return -90 <= lat <= 90 and -180 <= lon <= 180 and not (lat == 0 and lon == 0)
    except Exception:
        return False


def _geocode_open_meteo(name: str) -> Optional[Dict[str, Any]]:
    if production_provider_hold("open_meteo_geocoding"):
        return None
    q = urllib.parse.urlencode({"name": name, "count": 5, "language": "vi", "format": "json"})
    req = urllib.request.Request("https://geocoding-api.open-meteo.com/v1/search?" + q, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            data = json.loads(r.read().decode("utf-8"))
        rows = data.get("results") or []
        # Prefer Vietnam results when the provider returns multiple countries.
        rows = sorted(rows, key=lambda x: 0 if str(x.get("country_code", "")).upper() == "VN" else 1)
        for row in rows:
            if _valid(row.get("latitude"), row.get("longitude")):
                return {"lat": float(row["latitude"]), "lon": float(row["longitude"]),
                        "label": row.get("name") or name, "provider": "open_meteo_geocoding",
                        "country_code": row.get("country_code")}
    except Exception:
        pass
    return None


def _geocode_osm(name: str) -> Optional[Dict[str, Any]]:
    if production_provider_hold("osm_nominatim"):
        return None
    q = urllib.parse.urlencode({"q": name + ", Vietnam", "format": "jsonv2", "limit": 5, "addressdetails": 1})
    req = urllib.request.Request("https://nominatim.openstreetmap.org/search?" + q, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            rows = json.loads(r.read().decode("utf-8"))
        for row in rows or []:
            address = row.get("address") if isinstance(row.get("address"), dict) else {}
            # Nominatim's public endpoint is queried for Vietnam only; reject
            # results without an explicit Vietnam country code to avoid silently
            # attaching a similarly named place in another country.
            if str(address.get("country_code") or "").lower() != "vn":
                continue
            if _valid(row.get("lat"), row.get("lon")):
                return {"lat": float(row["lat"]), "lon": float(row["lon"]),
                        "label": row.get("display_name") or name, "provider": "osm_nominatim",
                        "osm_type": row.get("type"), "address": address}
    except Exception:
        pass
    return None


def _resolve(name: str) -> Optional[Dict[str, Any]]:
    a = _geocode_open_meteo(name)
    b = _geocode_osm(name)
    if a and b:
        # Agreement within ~25 km is enough for a destination-level coordinate.
        from math import radians, sin, cos, asin, sqrt
        dp, dl = radians(b["lat"]-a["lat"]), radians(b["lon"]-a["lon"])
        x = sin(dp/2)**2 + cos(radians(a["lat"]))*cos(radians(b["lat"]))*sin(dl/2)**2
        km = 6371 * 2 * asin(sqrt(max(0, min(1, x))))
        if km <= 25:
            return {"lat": round((a["lat"]+b["lat"])/2, 6), "lon": round((a["lon"]+b["lon"])/2, 6),
                    "source": "open_meteo+osm", "confidence": "HIGH", "distance_between_sources_km": round(km, 2),
                    "provider_labels": [a["label"], b["label"]]}
        # Prefer OSM for named POIs when providers disagree materially; keep the disagreement visible.
        return {"lat": b["lat"], "lon": b["lon"], "source": "osm_nominatim", "confidence": "MEDIUM",
                "distance_between_sources_km": round(km, 2), "provider_labels": [a["label"], b["label"]]}
    if a:
        return {"lat": a["lat"], "lon": a["lon"], "source": a["provider"], "confidence": "MEDIUM", "provider_labels": [a["label"]]}
    if b:
        return {"lat": b["lat"], "lon": b["lon"], "source": b["provider"], "confidence": "MEDIUM", "provider_labels": [b["label"]]}
    return None


def _collect_targets() -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    def add(name: Any, lat: Any = None, lon: Any = None, source: str = "warehouse"):
        n = str(name or "").strip()
        if len(n) < 2 or len(n) > 180:
            return
        key = _norm(n)
        if key in out:
            if _valid(lat, lon) and not _valid(out[key].get("lat"), out[key].get("lon")):
                out[key].update(lat=float(lat), lon=float(lon), source=source, curated=True)
            return
        out[key] = {"name": n, "lat": float(lat) if _valid(lat, lon) else None,
                    "lon": float(lon) if _valid(lat, lon) else None, "source": source,
                    "curated": bool(_valid(lat, lon))}

    # Canonical destination catalog.
    try:
        from destination_catalog import DESTINATIONS
        for d in DESTINATIONS:
            add(d.get("name"), d.get("lat"), d.get("lon"), "destination_catalog")
            for h in d.get("highlights") or []:
                add(h, source="destination_highlight")
    except Exception:
        pass

    for fn in ("seed_v2.json", "auto_seed.json", "seed.json", "smart_knowledge_cache.json", "khamphadisan_seed_2026.json"):
        data = _load(WAREHOUSE / fn, {})
        def walk(obj: Any):
            if isinstance(obj, dict):
                if obj.get("name") or obj.get("place") or obj.get("location"):
                    add(obj.get("name") or obj.get("place") or obj.get("location"), obj.get("lat") or obj.get("latitude"), obj.get("lon") or obj.get("longitude"), fn)
                for v in obj.values(): walk(v)
            elif isinstance(obj, list):
                for v in obj: walk(v)
        walk(data)

    # Acquisition state can contain newly discovered profile names.
    for path in [ROOT / "data" / "acquisition", ROOT / "data" / "learning"]:
        if path.exists():
            for fp in path.rglob("*.json"):
                walk = _load(fp, {})
                def scan(obj: Any):
                    if isinstance(obj, dict):
                        add(obj.get("name") or obj.get("canonical_name") or obj.get("place"), obj.get("lat") or obj.get("latitude"), obj.get("lon") or obj.get("longitude"), fp.name)
                        for v in obj.values(): scan(v)
                    elif isinstance(obj, list):
                        for v in obj: scan(v)
                scan(walk)
    return out


def main() -> Dict[str, Any]:
    existing = _load(INDEX, {"version": "2.0", "records": {}, "updated_at": None})
    records = existing.get("records") if isinstance(existing, dict) else {}
    if not isinstance(records, dict): records = {}
    targets = _collect_targets()
    stats = {"targets": len(targets), "checked": 0, "new_coordinates": 0, "refreshed": 0, "unchanged": 0, "errors": 0, "unresolved": 0}
    errors=[]
    for key, target in list(targets.items())[:MAX_TARGETS]:
        current = records.get(key) or {}
        if _valid(current.get("lat"), current.get("lon")) and not (REFRESH_CURATED and target.get("curated")):
            stats["unchanged"] += 1
            continue
        stats["checked"] += 1
        try:
            resolved = _resolve(target["name"])
            if not resolved:
                stats["unresolved"] += 1
                continue
            was_valid = _valid(current.get("lat"), current.get("lon"))
            records[key] = {**current, "name": target["name"], **resolved,
                             "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                             "source_query": target["name"]}
            if was_valid: stats["refreshed"] += 1
            else: stats["new_coordinates"] += 1
        except Exception as exc:
            stats["errors"] += 1
            errors.append({"name": target["name"], "error": str(exc)[:200]})
        # Respect the public Nominatim usage policy (at most one request/second).
        time.sleep(NOMINATIM_MIN_INTERVAL_SECONDS)
    payload = {"version": "2.0-coordinate-engine", "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
               "policy": {"overwrite_curated": REFRESH_CURATED, "validation": "open-meteo + osm when both available", "max_distance_between_sources_km": 25},
               "records": records, "stats": stats, "errors": errors[:50]}
    _save(INDEX, payload)
    print(json.dumps(stats, ensure_ascii=False))
    return stats

if __name__ == "__main__":
    main()
