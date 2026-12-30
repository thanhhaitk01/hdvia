"""HDVIA vendor-neutral open/public data adapter layer.

All providers are optional and fail closed. No API key is stored in source.
Live calls are bounded, cached, and exposed through a single orchestration surface.
"""
from __future__ import annotations
import os, time, json, hashlib, threading, copy
from collections import OrderedDict
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from provider_budget import remaining, bounded_timeout, submit_with_budget
from forecast_recovery import fetch_forecast
from weather_tour_analysis import (
    FIELDS as FORECAST_FIELDS, LOCAL, align_forecast_slots, daily_rows, forecast_daily, planning_metric,
)
from typing import Any, Dict, Optional
from ai_gateway import build_ai_gateway_from_env
from public_apis import (
    weather as open_meteo_weather, geocode as open_meteo_geocode,
    route as osrm_route, reviewed_osrm_endpoint, air_quality as open_meteo_air_quality,
    marine as open_meteo_marine, search_place as osm_search_place,
    wikipedia_search, wikipedia_page, wikidata_search, overpass_query, sun_times,
    opentripmap_places, opentripmap_details,
    wikimedia_depicts_search, wikimedia_image_search, wikidata_entity, wikimedia_image_exact, wikimedia_image_geosearch, openverse_image_search,
    reverse_admin_lookup, production_provider_hold, provider_failure,
)

API_LAYER_VERSION = "1.30.1-hdv-giau-kinh-nghiem"


def _enabled(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _cache_key(prefix: str, payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return prefix + ":" + hashlib.sha256(raw.encode()).hexdigest()[:24]


def _provider_hold(provider: str, enabled: bool) -> Optional[Dict[str, Any]]:
    reason = production_provider_hold(provider)
    if enabled and not reason:
        return None
    result = {"ok": False, "disabled": True, "provider": provider}
    if reason:
        result.update(failure_class=reason, attempts=0)
    return result


def _route_cacheable(result, coords, *, alternatives=False):
    """Cache only receipts usable by the corresponding route consumer."""
    from math import isfinite
    from geo_temporal_intelligence import (
        alternative_route_options, geometry_matches_endpoints, route_payload,
    )

    def point(text):
        lon, lat = map(float, text.split(","))
        return {"lat": lat, "lon": lon}

    try:
        parts = coords.split(";")
        start, end = point(parts[0]), point(parts[-1])
        if alternatives:
            endpoints = ((start["lat"], start["lon"]), (end["lat"], end["lon"]))
            return bool(alternative_route_options(result, endpoints=endpoints))

        routes = route_payload(result).get("routes")
        if not routes or not isinstance(routes[0], dict):
            return False
        leg = routes[0]
        if any(type(v) not in (int, float) or not isfinite(v) or v <= 0
               for v in (leg.get("distance"), leg.get("duration"))):
            return False
        # Ordinary transfers support metrics without a polyline.
        return leg.get("geometry") is None or geometry_matches_endpoints(leg["geometry"], start, end)
    except (AttributeError, ValueError, TypeError, OverflowError):
        return False


class OpenAPIAdapter:
    supports_independent_images = True

    def __init__(self):
        self.timeout = max(2, min(int(os.getenv("HDVIA_OPEN_API_TIMEOUT", "10")), 30))
        self.live_routing = _enabled(
            "HDVIA_ENABLE_LIVE_ROUTING",
            _enabled("HDVIA_LIVE_ROUTING", False),
        )
        self.live_geocoding = _enabled("HDVIA_LIVE_GEOCODING", True)
        self.live_weather = _enabled("HDVIA_LIVE_WEATHER", True)
        self.live_air_quality = _enabled("HDVIA_LIVE_AIR_QUALITY", True)
        self.live_marine = _enabled("HDVIA_LIVE_MARINE", True)
        self.live_osm = _enabled("HDVIA_LIVE_OSM", True)
        self.live_wikidata = _enabled("HDVIA_LIVE_WIKIDATA", True)
        self.live_wikipedia = _enabled("HDVIA_LIVE_WIKIPEDIA", True)
        self.live_sun = _enabled("HDVIA_LIVE_SUN", True)
        self.live_opentripmap = _enabled("HDVIA_LIVE_OPENTRIPMAP", False)
        # Preserve callers' strict pixel-verification policy when its provider is held.
        self.live_image_vision = _enabled("HDVIA_IMAGE_VISION_VERIFY", bool(os.environ.get("GEMINI_API_KEY", "").strip()))
        self.ai_gateway = build_ai_gateway_from_env()
        self.cache_ttl = max(0, int(os.getenv("HDVIA_OPEN_API_CACHE_TTL", "900")))
        self.cache_ttls = {
            "weather": max(0, min(900, int(os.getenv("HDVIA_CACHE_TTL_WEATHER", "900")))),
            "marine": max(0, int(os.getenv("HDVIA_CACHE_TTL_MARINE", "300"))),
            "aqi": max(0, int(os.getenv("HDVIA_CACHE_TTL_AIR_QUALITY", "600"))),
            "image": max(0, int(os.getenv("HDVIA_CACHE_TTL_IMAGE", "21600"))),
            "openverse": max(0, int(os.getenv("HDVIA_CACHE_TTL_OPENVERSE", "21600"))),
            "geocode": max(0, int(os.getenv("HDVIA_CACHE_TTL_GEOCODE", "86400"))),
            "osm": max(0, int(os.getenv("HDVIA_CACHE_TTL_OSM", "86400"))),
            "wikidata": max(0, int(os.getenv("HDVIA_CACHE_TTL_WIKIDATA", "86400"))),
            "wikipedia": max(0, int(os.getenv("HDVIA_CACHE_TTL_WIKIPEDIA", "86400"))),
            "sun": max(0, int(os.getenv("HDVIA_CACHE_TTL_SUN", "21600"))),
            "route": max(0, int(os.getenv("HDVIA_CACHE_TTL_ROUTE", "900"))),
            "image_truth": max(0, int(os.getenv("HDVIA_CACHE_TTL_IMAGE_TRUTH", "86400"))),
        }
        self._cache: Dict[str, tuple[float, Dict[str, Any]]] = OrderedDict()
        self._cache_lock = threading.RLock()
        self._cache_slots = [threading.Lock() for _ in range(64)]
        self._cache_max_entries = 512

    def _cached(self, key: str, fn, *, ttl: Optional[int] = None, cacheable=None):
        effective_ttl = self.cache_ttl if ttl is None else ttl
        # Same-key requests share one provider call per worker. Lock stripes
        # bound memory; separate keys can proceed concurrently.
        slot = self._cache_slots[hash(key) % len(self._cache_slots)]
        left = remaining()
        acquired = slot.acquire() if left is None else slot.acquire(timeout=left)
        if not acquired:
            return {"ok": False, "error": "external_data_budget_exhausted", "cache": "miss",
                    "freshness": {"state": "ERROR", "fetched_at": None, "age_seconds": None, "ttl_seconds": effective_ttl}}
        try:
            now = time.time()
            with self._cache_lock:
                hit = self._cache.get(key)
                if hit and effective_ttl > 0 and 0 <= now - hit[0] < effective_ttl:
                    self._cache.move_to_end(key)
                    out = copy.deepcopy(hit[1])
                    out["cache"] = "hit"
                    out["freshness"] = {"state": "CACHE", "fetched_at": hit[0],
                        "age_seconds": round(now-hit[0], 1), "ttl_seconds": effective_ttl}
                    return out
                self._cache.pop(key, None)
            try:
                bounded_timeout(1.0)
                out = fn()
                if not isinstance(out, dict):
                    out = {"ok": False, "error": "invalid_response"}
            except Exception as exc:
                out = {"ok": False, **provider_failure(exc)}
            out = dict(out)
            if out.get("ok"):
                fetched_at = time.time()
                if effective_ttl > 0 and (cacheable is None or cacheable(out)):
                    with self._cache_lock:
                        self._cache[key] = (fetched_at, copy.deepcopy(out))
                        self._cache.move_to_end(key)
                        while len(self._cache) > self._cache_max_entries:
                            self._cache.popitem(last=False)
                out["freshness"] = {"state":"LIVE", "fetched_at":fetched_at, "age_seconds":0, "ttl_seconds":effective_ttl}
            else:
                out["freshness"] = {"state":"ERROR", "fetched_at":None, "age_seconds":None, "ttl_seconds":effective_ttl}
            out["cache"] = "miss"
            return out
        finally:
            slot.release()

    def reverse_admin(self, lat: float, lon: float) -> Dict[str, Any]:
        if hold := _provider_hold("osm_nominatim", self.live_osm):
            return hold
        # Exact coordinates; no rounding that could cross commune boundaries.
        return self._cached(_cache_key("reverse_admin", [lat, lon]), lambda: reverse_admin_lookup(lat, lon), ttl=self.cache_ttls["osm"])

    def weather(self, lat: float, lon: float, days: int = 7) -> Dict[str, Any]:
        if self.live_weather and os.getenv("HDVIA_WEATHER_PROVIDER") == "visual_crossing":
            from hdvia_free_weather import fetch
            from hdvia_weather_cache import fetch_shared
            result = fetch_shared(fetch, lat, lon, days, provider="visual_crossing")
            if result.get("ok"):
                return {**result, "forecast_coverage":"COMPLETE"}
            return {**result, "provider":"visual_crossing"}
        if hold := _provider_hold("open_meteo", self.live_weather):
            return hold
        from weather_shared import complete, failure, fetch_shared, scope
        if _enabled("HDVIA_SHARED_WEATHER_CACHE", False):
            result = fetch_shared(open_meteo_weather, lat, lon, days, ttl=self.cache_ttls["weather"])
            return {**result, "forecast_coverage": "COMPLETE"} if result.get("ok") else result
        try:
            key, local_day = scope(lat, lon, days, time.time())
        except (ValueError, OverflowError):
            return failure("WEATHER_SCOPE_INVALID")

        def fetch_current():
            result = fetch_forecast(open_meteo_weather, lat, lon, days)
            if not isinstance(result, dict) or result.get("ok") is not True:
                return result
            daily = forecast_daily(result, lat, lon)
            rows = daily_rows(daily, local_day, days=days)
            if not rows:
                return {**failure("WEATHER_SCOPE_OR_DATA_INVALID"), "attempts": result.get("attempts", 0)}
            if complete(result, lat, lon, days, local_day):
                return {**result, "forecast_coverage": "COMPLETE"}
            slots = align_forecast_slots(rows, local_day, days=days)
            daily = {field: [planning_metric(row, metric) for row in slots]
                     for metric, field in FORECAST_FIELDS.items()}
            daily["time"] = [row["date"] for row in slots]
            return {**result, "data": {**result["data"], "daily": daily}, "forecast_coverage": "PARTIAL"}

        result = self._cached("weather:" + key, fetch_current, ttl=self.cache_ttls["weather"])
        if result.get("ok") and datetime.fromtimestamp(time.time(), LOCAL).date() != local_day:
            # A fetch or the per-key queue can straddle midnight.
            return {**failure("WEATHER_LOCAL_DAY_CHANGED"), "attempts": result.get("attempts", 0)}
        return result

    @staticmethod
    def met_norway_preview(payload, lat, lon, *, days=7, now=None):
        """Offline candidate comparison only; not a fallback or live fetch."""
        from met_norway_preview import normalize
        return normalize(payload, lat, lon, days=days, now=now)

    def geocode(self, name: str) -> Dict[str, Any]:
        if hold := _provider_hold("open_meteo_geocoding", self.live_geocoding):
            return hold
        return self._cached(_cache_key("geocode", [name]), lambda: open_meteo_geocode(name, 5, "vi"), ttl=self.cache_ttls["geocode"])

    def geocode_exact(self, name: str, *, entity_id=None) -> Dict[str, Any]:
        """Bounded identity-scoped cache; ambiguous results are never retained."""
        if hold := _provider_hold("open_meteo_geocoding", self.live_geocoding):
            return hold
        from geo_temporal_intelligence import exact_vietnam_geocode
        def fetch():
            result=open_meteo_geocode(name, 5, "vi")
            if exact_vietnam_geocode(name,result) is None:
                return {"ok":False,"error":"unresolved_geocode_identity"}
            return result
        return self._cached(_cache_key("geocode_exact",[name,entity_id or ""]),
                            fetch,ttl=self.cache_ttls["geocode"])

    def route(self, coords: str, profile: str = "driving", *, alternatives: bool = False) -> Dict[str, Any]:
        if not self.live_routing:
            return {"ok": False, "disabled": True, "provider": "osrm"}
        endpoint = reviewed_osrm_endpoint(profile)
        if endpoint is None:
            return {"ok": False, "disabled": True, "provider": "osrm", "failure_class": "REVIEWED_ENDPOINT_REQUIRED"}
        inputs = [endpoint, coords, profile]
        if alternatives:
            return self._cached(_cache_key("route_alternatives", inputs),
                                lambda: osrm_route(coords, profile, alternatives=True),
                                ttl=self.cache_ttls["route"],
                                cacheable=lambda out: _route_cacheable(out, coords, alternatives=True))
        return self._cached(_cache_key("route", inputs), lambda: osrm_route(coords, profile),
                            ttl=self.cache_ttls["route"],
                            cacheable=lambda out: _route_cacheable(out, coords))

    def air_quality(self, lat: float, lon: float) -> Dict[str, Any]:
        if hold := _provider_hold("open_meteo_air_quality", self.live_air_quality):
            return hold
        return self._cached(_cache_key("aqi", [lat, lon]), lambda: open_meteo_air_quality(lat, lon), ttl=self.cache_ttls["aqi"])

    def marine(self, lat: float, lon: float) -> Dict[str, Any]:
        if hold := _provider_hold("open_meteo_marine", self.live_marine):
            return hold
        return self._cached(_cache_key("marine", [lat, lon]), lambda: open_meteo_marine(lat, lon), ttl=self.cache_ttls["marine"])

    def osm_search(self, q: str, limit: int = 5) -> Dict[str, Any]:
        if hold := _provider_hold("osm_nominatim", self.live_osm):
            return hold
        return self._cached(_cache_key("osm", [q, limit]), lambda: osm_search_place(q, limit), ttl=self.cache_ttls["osm"])

    def wikidata(self, q: str, limit: int = 5) -> Dict[str, Any]:
        if not self.live_wikidata:
            return {"ok": False, "disabled": True, "provider": "wikidata"}
        return self._cached(_cache_key("wikidata", [q, limit]), lambda: wikidata_search(q, limit), ttl=self.cache_ttls["wikidata"])

    def wikipedia_page(self, title: str, lang: str = "vi") -> Dict[str, Any]:
        if not self.live_wikipedia:
            return {"ok": False, "disabled": True, "provider": "wikipedia"}
        return self._cached(_cache_key("wikipedia_page", [title, lang]), lambda: wikipedia_page(title, lang), ttl=self.cache_ttls["wikipedia"])

    def wikipedia(self, q: str, lang: str = "vi", limit: int = 5) -> Dict[str, Any]:
        if not self.live_wikipedia:
            return {"ok": False, "disabled": True, "provider": "wikipedia"}
        return self._cached(_cache_key("wikipedia", [q, lang, limit]), lambda: wikipedia_search(q, lang, limit), ttl=self.cache_ttls["wikipedia"])

    def overpass(self, query: str) -> Dict[str, Any]:
        if not self.live_osm:
            return {"ok": False, "disabled": True, "provider": "overpass"}
        return self._cached(_cache_key("overpass", query), lambda: overpass_query(query))

    def sun(self, lat: float, lon: float, date: Optional[str] = None) -> Dict[str, Any]:
        if not self.live_sun:
            return {"ok": False, "disabled": True, "provider": "sunrise_sunset"}
        return self._cached(_cache_key("sun", [lat, lon, date]), lambda: sun_times(lat, lon, date), ttl=self.cache_ttls["sun"])

    def opentripmap_places(self, lat: float, lon: float, radius: int = 5000, kinds: str = "interesting_places") -> Dict[str, Any]:
        if hold := _provider_hold("opentripmap", self.live_opentripmap):
            return hold
        return self._cached(_cache_key("otm_places", [lat, lon, radius, kinds]), lambda: opentripmap_places(lat, lon, radius, kinds), ttl=self.cache_ttl)

    def opentripmap_details(self, xid: str) -> Dict[str, Any]:
        if hold := _provider_hold("opentripmap", self.live_opentripmap):
            return hold
        return self._cached(_cache_key("otm_detail", xid), lambda: opentripmap_details(xid), ttl=self.cache_ttl)

    def image(self, name: str) -> Dict[str, Any]:
        return self._cached(_cache_key("image", name), lambda: wikimedia_image_search(name), ttl=self.cache_ttls["image"])

    def wikidata_entity(self, entity_id: str) -> Dict[str, Any]:
        return self._cached(_cache_key("wikidata_entity", entity_id), lambda: wikidata_entity(entity_id), ttl=self.cache_ttls["wikidata"])

    def image_depicts(self, entity_id: str) -> Dict[str, Any]:
        if hold := _provider_hold("wikimedia_commons", self.live_wikidata and self.live_image_vision):
            return hold
        return self._cached(_cache_key("commons_p180", entity_id),
                            lambda: wikimedia_depicts_search(entity_id), ttl=self.cache_ttls["image"])

    def image_exact(self, title: str) -> Dict[str, Any]:
        return self._cached(_cache_key("image_exact", title), lambda: wikimedia_image_exact(title), ttl=self.cache_ttls["image"])

    def openverse_image(self, name: str, limit: int = 5, *, independent_reference_only=False) -> Dict[str, Any]:
        if independent_reference_only:
            if hold := _provider_hold("openverse", self.live_image_vision):
                return hold
            # Ordinary results can include Commons mirrors. Never share that cache.
            return self._cached(_cache_key("openverse_independent", [name, limit]),
                                lambda: openverse_image_search(name, limit, independent_reference_only=True),
                                ttl=self.cache_ttls["openverse"],
                                cacheable=lambda r: isinstance(r.get("data"), dict)
                                and isinstance(r["data"].get("results"), list))
        return self._cached(_cache_key("openverse", [name, limit]), lambda: openverse_image_search(name, limit), ttl=self.cache_ttls["openverse"])

    def verify_image(self, image_url: str, entity_name: str, context: str = "") -> Dict[str, Any]:
        if not self.live_image_vision:
            return {"ok": False, "status": "DISABLED", "provider": "image_vision"}
        return self._cached(_cache_key("image_truth", [image_url, entity_name, context]), lambda: self.ai_gateway.verify_image(image_url, entity_name=entity_name, context=context), ttl=self.cache_ttls["image_truth"])

    def image_geosearch(self, lat: float, lon: float, radius_m: int = 5000, limit: int = 10) -> Dict[str, Any]:
        key=_cache_key("image_geo", [lat, lon, radius_m, limit])
        return self._cached(key, lambda: wikimedia_image_geosearch(lat, lon, radius_m, limit), ttl=self.cache_ttls["image"])

    def enrich_destination(self, name: str, lat: Optional[float] = None, lon: Optional[float] = None) -> Dict[str, Any]:
        """Read-only enrichment; does not claim external data is verified knowledge."""
        out: Dict[str, Any] = {"ok": True, "query": name, "sources": []}
        from geo_temporal_intelligence import exact_vietnam_geocode, validated_coordinate_pair
        if lat is None or lon is None:
            geo = self.geocode_exact(name)
            out["geocode"] = geo
            lat, lon = exact_vietnam_geocode(name, geo) or (None, None)
        pair = validated_coordinate_pair(lat, lon)
        if pair is not None:
            lat, lon = pair
            out["coordinates"] = {"lat": lat, "lon": lon}
            out["weather"] = self.weather(lat, lon, 7)
            out["air_quality"] = self.air_quality(lat, lon)
            out["sun"] = self.sun(lat, lon)
            out["marine"] = self.marine(lat, lon)
            out["osm"] = self.osm_search(name, 5)
            out["opentripmap"] = self.opentripmap_places(lat, lon, 5000)
        out["wikidata"] = self.wikidata(name, 5)
        out["wikipedia"] = self.wikipedia(name, "vi", 5)
        return out


    def probe_connectivity(self, place: str = "Chùa Cầu Hội An", lat: float = 15.8777, lon: float = 108.3268) -> Dict[str, Any]:
        """Live, read-only smoke test for public providers.

        The route check requires live routing permission and a reviewed
        endpoint and reaches it directly to avoid returning a cached result.
        """
        import time as _time
        checks = {
            "weather": lambda: open_meteo_weather(lat, lon, 7),
            "geocoding": lambda: open_meteo_geocode(place, 5, "vi"),
            "routing": lambda: (osrm_route(f"{lon},{lat};108.2068,16.0471", "driving")
                                if self.live_routing and reviewed_osrm_endpoint() else
                                {"ok": False, "disabled": True, "provider": "osrm"}),
            "air_quality": lambda: open_meteo_air_quality(lat, lon),
            "marine": lambda: open_meteo_marine(lat, lon),
            "osm": lambda: osm_search_place(place, 3),
            "wikipedia": lambda: wikipedia_search(place, "vi", 3),
            "wikidata": lambda: wikidata_search(place, 3),
            "sun": lambda: sun_times(lat, lon),
            "image": lambda: wikimedia_image_search(place),
        }
        def timed_check(name, fn):
            started = _time.perf_counter()
            try:
                result = fn()
                result = result if isinstance(result, dict) else {}
                ok = bool(result.get("ok"))
                return {
                    "status": "LIVE" if ok else "DISABLED" if result.get("disabled") else "ERROR",
                    "ok": ok,
                    "provider": result.get("provider", name),
                    "status_code": result.get("status_code"),
                    "response_ms": round((_time.perf_counter() - started) * 1000, 1),
                    "cache": result.get("cache"),
                    "freshness": result.get("freshness"),
                    "error": result.get("error"),
                }
            except Exception as exc:
                return {
                    "status": "ERROR",
                    "ok": False,
                    "provider": name,
                    "response_ms": round((_time.perf_counter() - started) * 1000, 1),
                    **provider_failure(exc),
                }

        out: Dict[str, Any] = {}
        with ThreadPoolExecutor(max_workers=len(checks)) as ex:
            futures = {submit_with_budget(ex, timed_check, name, fn): name for name, fn in checks.items()}
            for future in as_completed(futures):
                name = futures[future]
                try:
                    out[name] = future.result()
                except TimeoutError as exc:
                    out[name] = {"status":"ERROR","ok":False,"provider":name,
                                 "response_ms":0.0,**provider_failure(exc)}
        live = sum(1 for v in out.values() if v.get("ok"))
        total = len(out)
        return {
            "ok": live == total,
            "summary": {"live": live, "error": total - live, "total": total},
            "place": place,
            "coordinates": {"lat": lat, "lon": lon},
            "checks": out,
            "checked_at": time.time(),
        }

    def status(self) -> Dict[str, Any]:
        def availability(provider, configured):
            hold = production_provider_hold(provider)
            return {"provider": provider, "enabled": configured and not hold, "hold": hold}

        nominatim = availability("osm_nominatim", self.live_osm)
        return {"version": API_LAYER_VERSION, "providers": {
            "weather": availability("visual_crossing" if os.getenv("HDVIA_WEATHER_PROVIDER") == "visual_crossing" else "open_meteo", self.live_weather),
            "geocoding": availability("open_meteo_geocoding", self.live_geocoding),
            "routing": {"provider":"osrm", "enabled": self.live_routing and reviewed_osrm_endpoint(None) is not None},
            "air_quality": availability("open_meteo_air_quality", self.live_air_quality),
            "marine": availability("open_meteo_marine", self.live_marine),
            "osm": {"provider":"osm_nominatim_overpass", "enabled": self.live_osm,
                    "nominatim_enabled": nominatim["enabled"], "nominatim_hold": nominatim["hold"]},
            "wikidata": {"provider":"wikidata", "enabled": self.live_wikidata},
            "wikipedia": {"provider":"wikipedia", "enabled": self.live_wikipedia},
            "sun": {"provider":"sunrise_sunset", "enabled": self.live_sun},
            "image": {"provider":"wikimedia_commons", "enabled": True},
            "image_vision": {"provider": "gemini_multimodal", "enabled": False,
                             "verification_required": self.live_image_vision,
                             "status": "HOLD_AI_VISION_UNMETERED"},
            "opentripmap": {**availability("opentripmap", self.live_opentripmap), "requires_key": True},
        }, "cache_ttl_seconds": self.cache_ttl, "cache_ttls_seconds": self.cache_ttls}


OPEN_API_ADAPTER = OpenAPIAdapter()
