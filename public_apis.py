"""Free/public travel-data providers for HDVIA.

Providers are read-only and use official/public HTTP endpoints. They are exposed
through one normalized adapter surface so Journey/Conversation layers can call
external data without coupling themselves to a vendor.
"""
from __future__ import annotations

import json
import math
from email.utils import parsedate_to_datetime
import os
import urllib.parse
import urllib.request
import urllib.error
import threading
import re
import time
from datetime import datetime, timezone
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional
from provider_budget import bounded_timeout, can_wait, budget_lock
from weather_tour_analysis import LOCAL as WEATHER_TIMEZONE


class PublicAPIError(Exception):
    pass


class InvalidPublicPayload(PublicAPIError):
    """A successful HTTP response is not necessarily usable API data."""


class ProviderReportedError(PublicAPIError):
    """A provider returned an explicit error envelope, even with HTTP 200."""
    def __init__(self, status_code, code=None):
        super().__init__("Public API reported an error")
        self.status_code = status_code
        self.code = code if isinstance(code, str) and code in {"maxlag", "ratelimited", "readonly"} else None


def _check_provider_envelope(provider, data, status_code):
    # Refuse ambiguous OSRM replies before any consumer can use the first
    # response, even when the response would not qualify for caching.
    if provider == "osrm" and (status_code != 200 or not isinstance(data, dict) or "code" not in data):
        raise InvalidPublicPayload("Invalid OSRM response status or envelope")
    if not isinstance(data, dict):
        return data
    error = data.get("error")
    if error:
        raise ProviderReportedError(status_code, error.get("code") if isinstance(error, dict) else None)
    if (provider == "osrm" and "code" in data and data["code"] != "Ok") or (
            provider == "sunrise_sunset" and "status" in data and data["status"] != "OK") or (
            provider in {"overpass", "overpass_osm"} and data.get("remark")):
        raise ProviderReportedError(status_code)
    return data


def _decode_api_json(raw: bytes, encoding: str = "utf-8"):
    def reject_constant(_value):
        raise ValueError("Non-finite JSON value")
    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Non-finite JSON number")
        return number
    def unique_keys(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("Duplicate JSON key")
            obj[key] = value
        return obj
    try:
        data = json.loads(raw.decode(encoding), parse_constant=reject_constant,
                          parse_float=finite_float, object_pairs_hook=unique_keys)
    except (UnicodeError, LookupError, ValueError) as exc:
        raise InvalidPublicPayload("Public API returned invalid JSON") from exc
    if not isinstance(data, (dict, list)):
        raise InvalidPublicPayload("Public API returned an unsupported JSON shape")
    return data


# Honor public-provider limits across repeated requests in the same worker.
_HOST_MIN_INTERVAL = {
    "nominatim.openstreetmap.org": 1.1,
    "overpass-api.de": 2.0,
    "commons.wikimedia.org": 1.0,
    "en.wikipedia.org": 1.0,
    "vi.wikipedia.org": 1.0,
    "vi.wikivoyage.org": 1.0,
    "www.wikidata.org": 0.5,
    "geocoding-api.open-meteo.com": 0.5,
    "api.crossref.org": 1.1,
}
_HOST_LOCKS: dict[str, threading.Lock] = {}
_HOST_LAST_REQUEST: dict[str, float] = {}
_HOST_LOCKS_GUARD = threading.Lock()


def _throttle_public_host(url: str) -> None:
    host = urllib.parse.urlsplit(url).hostname or ""
    interval = _HOST_MIN_INTERVAL.get(host, 0.0)
    if interval <= 0:
        return
    with _HOST_LOCKS_GUARD:
        lock = _HOST_LOCKS.setdefault(host, threading.Lock())
    with budget_lock(lock):
        now = time.monotonic()
        wait = interval - (now - _HOST_LAST_REQUEST.get(host, 0.0))
        if wait > 0:
            if not can_wait(wait):
                raise TimeoutError('External data throttle budget exhausted')
            time.sleep(wait)
        _HOST_LAST_REQUEST[host] = time.monotonic()


def _retry_delay(error: urllib.error.HTTPError, attempt: int) -> float:
    retry_after = error.headers.get("Retry-After") if error.headers else None
    if retry_after:
        try:
            delay = float(retry_after)
            if math.isfinite(delay) and delay >= 0:
                return delay
        except (TypeError, ValueError):
            pass
        try:
            retry_at = parsedate_to_datetime(retry_after)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            pass
    return min(0.5 * (2 ** attempt), 4.0)


# Explicit long Retry-After windows must survive distinct requests in one
# worker, not just the original retry loop. No distributed quota guarantee.
_HOST_COOLDOWN_LOCK = threading.Lock()
_HOST_COOLDOWN_UNTIL: dict[str, float] = {}


def _cooldown_remaining(url):
    host = urllib.parse.urlsplit(url).hostname or ""
    with _HOST_COOLDOWN_LOCK:
        now = time.monotonic()
        for key in list(_HOST_COOLDOWN_UNTIL):
            if _HOST_COOLDOWN_UNTIL[key] <= now:
                del _HOST_COOLDOWN_UNTIL[key]
        return max(0.0, _HOST_COOLDOWN_UNTIL.get(host, 0.0) - now)


def _retain_long_retry_after(url, error, attempt):
    if error.code not in (429, 503) or not error.headers or not error.headers.get("Retry-After"):
        return
    delay = _retry_delay(error, attempt)
    if delay <= 8.0:
        return
    host = urllib.parse.urlsplit(url).hostname or ""
    with _HOST_COOLDOWN_LOCK:
        _HOST_COOLDOWN_UNTIL[host] = max(_HOST_COOLDOWN_UNTIL.get(host, 0.0),
                                         time.monotonic() + delay)


_RETRYABLE_HTTP_CODES = {429, 502, 503, 504, 520, 521, 522, 523, 524, 529, 629}


class NoRedirectPublicAPI(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def production_provider_hold(provider: str) -> str | None:
    production = os.getenv("VERCEL_ENV", "").strip().lower() == "production"
    scheduled_acquisition = os.getenv("HDVIA_LEARNING_CANDIDATE_ONLY") == "1"
    if not (production or scheduled_acquisition):
        return None
    # The configured public hosts have no reviewed entitlement for this app's
    # hosted operation or recurring acquisition jobs.
    if provider in {"open_meteo", "open_meteo_geocoding", "open_meteo_air_quality", "open_meteo_marine"}:
        return "HOSTED_PROVIDER_LICENSE_REQUIRED"
    # Per-process clocks do not enforce a quota shared by serverless
    # instances, administrative jobs and the scheduled acquisition worker.
    if provider in {"osm_nominatim", "opentripmap", "geonames"}:
        return "SHARED_PROVIDER_LIMIT_REQUIRED"
    return None


@dataclass(frozen=True)
class PublicProvider:
    name: str
    base_url: str
    attribution: str
    rate_limit_note: str = ""

    def get(self, path: str = "", params: Optional[Mapping[str, Any]] = None, *, timeout: int = 12, max_attempts: int = 3, follow_redirects: bool = True) -> Dict[str, Any]:
        hold = production_provider_hold(self.name)
        if hold:
            return {"ok": False, "provider": self.name, "disabled": True,
                    "failure_class": hold, "attempts": 0}
        base = self.base_url.rstrip("/") + "/" + path.lstrip("/")
        query = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None}, doseq=True)
        url = base + ("?" + query if query else "")
        req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": os.getenv("HDVIA_API_USER_AGENT", "HDVIA-PublicAPI/1.25.2.4")})
        started = time.perf_counter()
        error: Exception | None = None
        max_attempts = max(1, min(3, int(max_attempts)))
        for attempt in range(max_attempts):
            try:
                bounded_timeout(timeout)
                _throttle_public_host(url)
                if (wait := _cooldown_remaining(url)) > 0:
                    return {"ok": False, "provider": self.name,
                            "failure_class": "RATE_LIMIT_COOLDOWN",
                            "error": "RATE_LIMIT_COOLDOWN", "status_code": None,
                            "error_type": "ProviderCooldown", "attempts": attempt,
                            "retry_after_seconds": wait, "attribution": self.attribution,
                            "latency_ms": round((time.perf_counter()-started)*1000, 1),
                            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}
                open_request = urllib.request.urlopen if follow_redirects else urllib.request.build_opener(NoRedirectPublicAPI()).open
                with open_request(req, timeout=bounded_timeout(timeout)) as resp:
                    raw = resp.read(2_000_001)
                    if len(raw) > 2_000_000:
                        raise InvalidPublicPayload("Public API response vượt 2 MB")
                    data = _check_provider_envelope(self.name, _decode_api_json(raw, resp.headers.get_content_charset() or "utf-8"), getattr(resp, "status", 200))
                    return {"ok": True, "provider": self.name, "status_code": getattr(resp, "status", 200), "data": data,
                            "attribution": self.attribution, "latency_ms": round((time.perf_counter()-started)*1000, 1),
                            "attempts": attempt + 1,
                            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}
            except urllib.error.HTTPError as exc:
                error = exc
                _retain_long_retry_after(url, exc, attempt)
                exc.close()
                if exc.code in _RETRYABLE_HTTP_CODES and attempt + 1 < max_attempts:
                    delay = _retry_delay(exc, attempt)
                    # Never shorten the provider's requested wait to fit
                    # our inline latency limit; fail closed instead.
                    if delay > 8.0 or not can_wait(delay):
                        break
                    time.sleep(delay)
                    continue
                break
            except (TimeoutError, urllib.error.URLError) as exc:
                error = exc
                if attempt + 1 < max_attempts:
                    delay = min(0.5 * (2 ** attempt), 4.0)
                    if not can_wait(delay):
                        break
                    time.sleep(delay)
                    continue
                break
            except Exception as exc:
                error = exc
                break
        error = error or PublicAPIError("Unknown public provider error")
        return {"ok": False, "provider": self.name, **provider_failure(error),
                "attribution": self.attribution,
                "latency_ms": round((time.perf_counter()-started)*1000, 1),
                "attempts": attempt + 1,
                "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}


def provider_failure(error):
    """Keep actionable diagnostics without exposing provider-controlled text."""
    status_code = (error.code if isinstance(error, urllib.error.HTTPError) else
                   error.status_code if isinstance(error, ProviderReportedError) else None)
    if type(status_code) is not int or not 100 <= status_code <= 599:
        status_code = None
    reason = error.reason if isinstance(error, urllib.error.URLError) else error
    failure_class = ("PROVIDER_REPORTED_ERROR" if isinstance(error, ProviderReportedError) else
                     "RATE_LIMIT" if status_code == 429 else
                     "HTTP_ERROR" if status_code is not None else
                     "TIMEOUT" if isinstance(reason, TimeoutError) else
                     "NETWORK_ERROR" if isinstance(error, urllib.error.URLError) else
                     "INVALID_PAYLOAD" if isinstance(error, InvalidPublicPayload) else
                     "OTHER_ERROR")
    error_type = ("ProviderReportedError" if isinstance(error, ProviderReportedError) else
                  "HTTPError" if isinstance(error, urllib.error.HTTPError) else
                  "URLError" if isinstance(error, urllib.error.URLError) else
                  "TimeoutError" if isinstance(error, TimeoutError) else
                  "InvalidPublicPayload" if isinstance(error, InvalidPublicPayload) else "ProviderError")
    return {"error": failure_class, "error_type": error_type,
            "status_code": status_code, "failure_class": failure_class,
            "provider_error_code": error.code if isinstance(error, ProviderReportedError) else None,
            "retry_after_seconds": _retry_delay(error, 0) if failure_class == "RATE_LIMIT" else None}


PROVIDERS = {
    "open_meteo": PublicProvider("open_meteo", "https://api.open-meteo.com", "Open-Meteo / CC BY 4.0"),
    "open_meteo_geocoding": PublicProvider("open_meteo_geocoding", "https://geocoding-api.open-meteo.com", "Open-Meteo / CC BY 4.0"),
    "open_meteo_air_quality": PublicProvider("open_meteo_air_quality", "https://air-quality-api.open-meteo.com", "Open-Meteo / CC BY 4.0"),
    "open_meteo_marine": PublicProvider("open_meteo_marine", "https://marine-api.open-meteo.com", "Open-Meteo / CC BY 4.0"),
    "osm_nominatim": PublicProvider("osm_nominatim", "https://nominatim.openstreetmap.org", "© OpenStreetMap contributors", "Public server: max 1 request/second; identify User-Agent."),
    "wikipedia": PublicProvider("wikipedia", "https://en.wikipedia.org", "Wikipedia / Wikimedia Foundation"),
    "wikidata": PublicProvider("wikidata", "https://www.wikidata.org", "Wikidata / Wikimedia Foundation"),
    "rest_countries": PublicProvider("rest_countries", "https://api.restcountries.com", "REST Countries"),
}


# Process-local forecast cooldown, shared across destination/cache keys.
# Never fabricate a forecast or use stale data when a provider refuses access.
_WEATHER_COOLDOWN_LOCK = threading.Lock()
_WEATHER_COOLDOWN_UNTIL = 0.0
_WEATHER_REQUEST_LOCK = threading.Lock()


def weather(lat: float, lon: float, days: int = 7) -> Dict[str, Any]:
    # Serialize only actual forecast requests within a worker. The cooldown
    # check and publication must happen inside this gate to avoid parallel
    # requests racing past the first 429. Cached responses bypass this gate.
    try:
        acquired = _WEATHER_REQUEST_LOCK.acquire(timeout=bounded_timeout(6))
    except TimeoutError:
        acquired = False
    if not acquired:
        return {"ok": False, "provider": "open_meteo",
                "error": "Weather request budget exhausted while waiting",
                "status_code": None, "failure_class": "WEATHER_QUEUE_TIMEOUT",
                "error_type": "TimeoutError", "attempts": 0,
                "attribution": PROVIDERS["open_meteo"].attribution,
                "latency_ms": 0.0,
                "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}
    try:
        return _weather_once(lat, lon, days)
    finally:
        _WEATHER_REQUEST_LOCK.release()


def _weather_once(lat: float, lon: float, days: int) -> Dict[str, Any]:
    global _WEATHER_COOLDOWN_UNTIL
    with _WEATHER_COOLDOWN_LOCK:
        left = _WEATHER_COOLDOWN_UNTIL - time.monotonic()
    if left > 0:
        return {"ok": False, "provider": "open_meteo",
                "error": "Weather provider cooldown after HTTP 429",
                "status_code": None, "failure_class": "RATE_LIMIT_COOLDOWN",
                "error_type": "ProviderCooldown", "attempts": 0,
                "retry_after_seconds": left,
                "attribution": PROVIDERS["open_meteo"].attribution,
                "latency_ms": 0.0, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}
    params = {
        "latitude": lat, "longitude": lon, "forecast_days": min(max(int(days), 1), 16),
        "timezone": WEATHER_TIMEZONE.key,
        "temperature_unit": "celsius", "wind_speed_unit": "kmh", "precipitation_unit": "mm",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max,precipitation_sum"
    }
    # Opt-in only, same existing provider, same request/limiter. Do not increase
    # default traffic or provider variable budget without an explicit release review.
    if os.getenv("HDVIA_HOURLY_FORECAST_ENABLED","").lower() in {"1","true","yes"}:
        params["hourly"]="precipitation_probability,wind_speed_10m,temperature_2m,weather_code"
    result = PROVIDERS["open_meteo"].get("/v1/forecast", params, timeout=6, max_attempts=1)
    if result.get("ok") is False and result.get("status_code") == 429:
        delay = result.get("retry_after_seconds")
        # Without a reliable header, wait at least 60 seconds. Never shorten
        # a valid longer Retry-After, sleep inline, or switch credentials.
        delay = delay if type(delay) in (int, float) and math.isfinite(delay) and delay >= 0 else 60
        with _WEATHER_COOLDOWN_LOCK:
            _WEATHER_COOLDOWN_UNTIL = max(_WEATHER_COOLDOWN_UNTIL,
                                         time.monotonic() + max(60, delay))
    return result


def geocode(name: str, count: int = 5, language: str = "vi") -> Dict[str, Any]:
    return PROVIDERS["open_meteo_geocoding"].get("/v1/search", {"name": name, "count": min(max(int(count), 1), 10), "language": language, "format": "json"})


def air_quality(lat: float, lon: float) -> Dict[str, Any]:
    return PROVIDERS["open_meteo_air_quality"].get("/v1/air-quality", {"latitude": lat, "longitude": lon, "hourly": "pm10,pm2_5,carbon_monoxide,nitrogen_dioxide,ozone,european_aqi", "timezone": "auto"})


def marine(lat: float, lon: float) -> Dict[str, Any]:
    return PROVIDERS["open_meteo_marine"].get("/v1/marine", {"latitude": lat, "longitude": lon, "hourly": "wave_height,wave_direction,wave_period", "timezone": "auto"})


def search_place(q: str, limit: int = 5) -> Dict[str, Any]:
    return PROVIDERS["osm_nominatim"].get("/search", {"q": q, "format": "jsonv2", "limit": min(max(int(limit), 1), 10), "addressdetails": 1})


def reverse_admin_lookup(lat: float, lon: float) -> Dict[str, Any]:
    """Optional administrative context: short timeout, no inline retry."""
    return PROVIDERS["osm_nominatim"].get("/reverse", {"lat": lat, "lon": lon, "format": "jsonv2", "addressdetails": 1, "zoom": 18}, timeout=2, max_attempts=1)


def reviewed_osrm_endpoint(profile: str | None = "driving") -> str | None:
    """Read the exact HTTPS service base approved by the operator."""
    profiles = {entry.strip() for entry in os.getenv("HDVIA_OSRM_REVIEWED_PROFILES", "driving").split(",")}
    profiles &= {"driving", "walking", "cycling"}
    if not profiles or profile is not None and profile not in profiles:
        return None
    value = os.getenv("HDVIA_OSRM_REVIEWED_BASE_URL", "").strip()
    if not value or any(character.isspace() for character in value):
        return None
    try:
        url = urllib.parse.urlsplit(value)
        hostname = (url.hostname or "").rstrip(".")
        if (url.scheme != "https" or not hostname or url.username is not None or url.password is not None
                or "?" in value or "#" in value or "\\" in value
                or hostname in {"router.project-osrm.org", "routing.openstreetmap.de"}):
            return None
        if url.port == 0:
            return None
    except ValueError:
        return None
    return value.rstrip("/")


def route(coords: str, profile: str = "driving", *, alternatives: bool = False) -> Dict[str, Any]:
    endpoint = reviewed_osrm_endpoint(profile)
    if endpoint is None:
        return {"ok": False, "disabled": True, "provider": "osrm", "failure_class": "REVIEWED_ENDPOINT_REQUIRED"}
    # One bounded routing call. Alternatives are requested only for an explicit
    # alternative-route question, not for every itinerary or ordinary distance.
    params = {"overview": "full", "geometries": "geojson", "steps": "false"}
    if alternatives:
        params.update(alternatives="true", steps="true")
    return PublicProvider("osrm", endpoint, "© OpenStreetMap contributors").get(
        f"/route/v1/{profile}/{coords}", params,
        timeout=int(os.getenv("HDVIA_ROUTE_TIMEOUT", "4")), max_attempts=1,
        follow_redirects=False,
    )


def wikipedia_page(title: str, lang: str = "en") -> Dict[str, Any]:
    """Fetch one Wikipedia page extract and canonical metadata."""
    title = str(title or "").strip()
    if not title:
        return {"ok": False, "provider": "wikipedia", "error": "missing_title"}
    p = PublicProvider("wikipedia", f"https://{lang}.wikipedia.org", "Wikipedia / Wikimedia Foundation")
    return p.get("/w/api.php", {
        "action": "query", "prop": "extracts|info", "explaintext": 1,
        "inprop": "url", "titles": title, "format": "json", "redirects": 1, "origin": "*"
    })


def wikipedia_search(q: str, lang: str = "en", limit: int = 5, **transport) -> Dict[str, Any]:
    p = PublicProvider("wikipedia", f"https://{lang}.wikipedia.org", "Wikipedia / Wikimedia Foundation")
    return p.get("/w/api.php", {"action": "query", "list": "search", "srsearch": q, "srlimit": min(max(int(limit), 1), 10), "format": "json", "origin": "*"}, **transport)


def wikidata_search(q: str, limit: int = 5, **transport) -> Dict[str, Any]:
    return PROVIDERS["wikidata"].get("/w/api.php", {"action": "wbsearchentities", "search": q, "language": "en", "format": "json", "limit": min(max(int(limit), 1), 10), "origin": "*"}, **transport)

def wikidata_entity(entity_id: str) -> Dict[str, Any]:
    """Fetch a small, read-only Wikidata entity envelope including P18."""
    entity_id = str(entity_id or "").strip().upper()
    if not re.fullmatch(r"Q\d+", entity_id):
        return {"ok": False, "provider": "wikidata", "error": "invalid_entity_id"}
    return PROVIDERS["wikidata"].get("/w/api.php", {
        "action": "wbgetentities", "ids": entity_id, "props": "claims|labels|descriptions|sitelinks",
        "languages": "vi|en", "format": "json", "origin": "*"
    })


def wikimedia_image_exact(title: str) -> Dict[str, Any]:
    """Fetch one exact Commons file by title; never performs fuzzy selection."""
    title = str(title or "").strip()
    if not title:
        return {"ok": False, "provider": "wikimedia_commons", "error": "missing_title"}
    if not title.lower().startswith("file:"):
        title = "File:" + title
    provider = PublicProvider("wikimedia_commons", "https://commons.wikimedia.org", "Wikimedia Commons / Wikimedia Foundation")
    return provider.get("/w/api.php", {
        "action": "query", "format": "json", "titles": title,
        "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 1200, "origin": "*"
    })


def wikimedia_image_geosearch(lat: float, lon: float, radius_m: int = 5000, limit: int = 10) -> Dict[str, Any]:
    """Search Commons media around an entity coordinate."""
    provider = PublicProvider("wikimedia_commons", "https://commons.wikimedia.org", "Wikimedia Commons / Wikimedia Foundation")
    return provider.get("/w/api.php", {
        "action": "query", "format": "json", "generator": "geosearch",
        "ggsnamespace": 6, "ggsradius": min(max(int(radius_m), 50), 10000),
        "ggscoord": f"{float(lat)}|{float(lon)}", "ggslimit": min(max(int(limit), 1), 20),
        "prop": "imageinfo|coordinates", "iiprop": "url|extmetadata", "iiurlwidth": 1200, "origin": "*"
    })



def wikimedia_depicts_search(entity_id: str) -> Dict[str, Any]:
    """Bounded Commons file search by depicts statement. Results are leads only."""
    if not isinstance(entity_id, str) or not re.fullmatch(r"Q[1-9][0-9]{0,14}", entity_id):
        return {"ok": False, "error": "invalid_entity_id"}
    provider = PublicProvider("wikimedia_commons", "https://commons.wikimedia.org",
                              "Wikimedia Commons / Wikimedia Foundation")
    return provider.get("/w/api.php", {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"haswbstatement:P180={entity_id} filetype:bitmap",
        "gsrnamespace": 6, "gsrlimit": 5, "prop": "imageinfo|coordinates",
        "iiprop": "url|extmetadata|size|mime", "origin": "*"
    }, max_attempts=1, follow_redirects=False)


def wikimedia_image_search(q: str, limit: int = 3) -> Dict[str, Any]:
    """Search Wikimedia Commons for a representative image of a place."""
    provider = PublicProvider("wikimedia_commons", "https://commons.wikimedia.org", "Wikimedia Commons / Wikimedia Foundation")
    return provider.get("/w/api.php", {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"{q} Vietnam", "gsrnamespace": 6, "gsrlimit": min(max(int(limit),1),10),
        "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 1000, "origin": "*"
    })

def country(name_or_code: str) -> Dict[str, Any]:
    # REST Countries v5 currently requires a bearer token for API calls. The
    # public demo key is intentionally not baked into HDVIA; deployment can set it.
    return PROVIDERS["rest_countries"].get(f"/countries/v5/name/{urllib.parse.quote(name_or_code)}", {"pretty": "0"})


def overpass_query(query: str) -> Dict[str, Any]:
    return _raw_post_json("https://overpass-api.de/api/interpreter", query, "overpass")


def sun_times(lat: float, lon: float, date: Optional[str] = None) -> Dict[str, Any]:
    return PublicProvider("sunrise_sunset", "https://api.sunrise-sunset.org", "Sunrise-Sunset.org").get("/json", {"lat": lat, "lng": lon, "date": date or "today", "formatted": 0})


def opentripmap_places(lat: float, lon: float, radius: int = 5000, kinds: str = "interesting_places") -> Dict[str, Any]:
    key = os.getenv("OPENTRIPMAP_API_KEY", "")
    if not key:
        return {"ok": False, "provider": "opentripmap", "disabled": True, "error": "OPENTRIPMAP_API_KEY not configured"}
    return PublicProvider("opentripmap", "https://api.opentripmap.com", "OpenTripMap / ODbL").get("/0.1/en/places/radius", {"radius": min(max(int(radius), 100), 50000), "lon": lon, "lat": lat, "kinds": kinds, "format": "json", "apikey": key}, follow_redirects=False)


def opentripmap_details(xid: str) -> Dict[str, Any]:
    key = os.getenv("OPENTRIPMAP_API_KEY", "")
    if not key:
        return {"ok": False, "provider": "opentripmap", "disabled": True, "error": "OPENTRIPMAP_API_KEY not configured"}
    return PublicProvider("opentripmap", "https://api.opentripmap.com", "OpenTripMap / ODbL").get(f"/0.1/en/places/xid/{urllib.parse.quote(xid)}", {"apikey": key}, follow_redirects=False)


def _raw_post_json(url: str, body: str, provider: str) -> Dict[str, Any]:
    encoded = urllib.parse.urlencode({"data": body}).encode("utf-8")
    req = urllib.request.Request(url, data=encoded, headers={"Accept":"application/json", "Content-Type":"application/x-www-form-urlencoded", "User-Agent": os.getenv("HDVIA_API_USER_AGENT", "HDVIA-PublicAPI/1.25.2.4")}, method="POST")
    try:
        bounded_timeout(12)
        _throttle_public_host(url)
        with urllib.request.urlopen(req, timeout=bounded_timeout(12)) as resp:
            raw = resp.read(2_000_001)
            if len(raw) > 2_000_000:
                raise InvalidPublicPayload("Public API response vượt 2 MB")
            return {"ok": True, "provider": provider, "status_code": getattr(resp, "status", 200), "data": _check_provider_envelope(provider, _decode_api_json(raw), getattr(resp, "status", 200)), "attribution":"© OpenStreetMap contributors"}
    except Exception as exc:
        if isinstance(exc, urllib.error.HTTPError):
            exc.close()
        return {"ok": False, "provider": provider, **provider_failure(exc),
                "attribution": "© OpenStreetMap contributors"}



def wikivoyage_search(q: str, lang: str = "vi", limit: int = 5, **transport) -> Dict[str, Any]:
    p = PublicProvider("wikivoyage", f"https://{lang}.wikivoyage.org", "Wikivoyage / Wikimedia Foundation")
    return p.get("/w/api.php", {"action":"query", "list":"search", "srsearch":q, "srlimit":min(max(int(limit),1),10), "format":"json", "origin":"*"}, **transport)

def rest_countries(name_or_code: str) -> Dict[str, Any]:
    return PROVIDERS["rest_countries"].get(f"/v3.1/name/{urllib.parse.quote(name_or_code)}", {})

def overpass_tourism(lat: float, lon: float, radius_m: int = 5000) -> Dict[str, Any]:
    r = min(max(int(radius_m),100),10000)
    q = f"[out:json][timeout:12];(nwr(around:{r},{float(lat)},{float(lon)})[tourism];nwr(around:{r},{float(lat)},{float(lon)})[historic];);out center tags 30;"
    return _raw_post_json("https://overpass-api.de/api/interpreter", q, "overpass_osm")

def openverse_image_search(q: str, limit: int = 5, *, independent_reference_only=False) -> Dict[str, Any]:
    """Search Openverse for openly licensed image candidates, never approved assets."""
    provider = PublicProvider("openverse", "https://api.openverse.org", "Openverse / per-asset licenses")
    params={"q":str(q or "").strip(),"page_size":min(max(int(limit),1),10)}
    if independent_reference_only:
        params.update(page_size=5,excluded_source="wikimedia",license_type="commercial",mature="false")
        return provider.get("/v1/images/",params,max_attempts=1,follow_redirects=False)
    return provider.get("/v1/images/",params)
