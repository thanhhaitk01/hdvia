"""HDVIA BETA 2.1 lightweight source collector.

Turns a Research Task into bounded observations using existing public API
helpers. It deliberately returns observations only; Validation/Memory decide
what becomes knowledge.
"""
from __future__ import annotations
import unicodedata
from typing import Any, Dict, List
from public_apis import (
    geocode, search_place, wikipedia_search, wikidata_search, wikivoyage_search,
    overpass_tourism, rest_countries, wikimedia_image_search, openverse_image_search,
    weather, opentripmap_places, route, air_quality, marine, sun_times
)
from source_registry import source_keys_for, status as registry_status
from universal_connector_manager import UniversalConnectorManager

VERSION = "2.4.2.4"


def _name_key(value: Any) -> str:
    raw = unicodedata.normalize("NFKD", str(value or ""))
    ascii_text = "".join(ch for ch in raw if not unicodedata.combining(ch))
    return " ".join("".join(ch.lower() if ch.isalnum() else " " for ch in ascii_text).split())


class SourceResearchEngine:
    def __init__(self, *, timeout_note: str = "bounded"):
        self.timeout_note = timeout_note
        self.connector_manager = UniversalConnectorManager(self)

    def registry_source_ids(self):
        return list(__import__("source_registry", fromlist=["SOURCES"]).SOURCES.keys())

    def collect(self, task: Dict[str, Any], *, limit: int = 5) -> Dict[str, Any]:
        domain = str(task.get("domain") or "GENERAL").upper()
        entity = str(task.get("entity") or "").strip()
        question = str(task.get("question") or "").strip()
        observations: List[Dict[str, Any]] = []
        source_results: List[Dict[str, Any]] = []
        skipped = []
        for source in source_keys_for(domain, configured_only=False):
            if not self.connector_manager.can_collect(source):
                skipped.append({"source": source, "reason": "NO_CONNECTOR"})
                continue
            if len(observations) >= max(1, int(limit)):
                break
            result = self._call(source, entity, question, task)
            source_results.append({"source": source, "ok": bool(result.get("ok")), "result": result})
            if result.get("ok"):
                observations.append(self._observation(source, entity, question, result, domain=domain))
        execution_ok = bool(source_results) and any(bool(x.get("ok")) for x in source_results)
        return {
            "ok": execution_ok,
            "version": VERSION,
            "entity": entity,
            "question": question,
            "domain": domain,
            "sources": source_results,
            "skipped_sources": skipped,
            "connector_capabilities": self.connector_manager.capabilities(),
            "observations": observations,
            "observation_count": len(observations),
            "execution_ok": execution_ok,
            "source_registry": registry_status(),
        }

    @staticmethod
    def _resolve_coordinates(entity: str) -> Dict[str, Any]:
        """Resolve coordinates only on an exact normalized Vietnamese place-name match."""
        query = _name_key(entity)
        if not query:
            return {"ok": False, "error": "missing_entity_for_geocoding"}
        lookup = geocode(entity, count=5, language="vi")
        if not lookup.get("ok"):
            return {"ok": False, "error": "geocoding_unavailable",
                    "geocoding_error": lookup.get("error")}
        data = lookup.get("data") or {}
        results = data.get("results") if isinstance(data, dict) else None
        matches = [
            row for row in (results or [])
            if isinstance(row, dict)
            and str(row.get("country_code") or "").lower() == "vn"
            and _name_key(row.get("name")) == query
            and row.get("latitude") is not None
            and row.get("longitude") is not None
        ]
        if len(matches) != 1:
            return {
                "ok": False,
                "error": "geocoding_match_not_unique",
                "candidate_count": len(matches),
            }
        match = matches[0]
        return {
            "ok": True,
            "latitude": float(match["latitude"]),
            "longitude": float(match["longitude"]),
            "matched_name": match.get("name"),
            "country_code": match.get("country_code"),
            "geocoding_provider": lookup.get("provider", "open_meteo_geocoding"),
        }

    def _call(self, source: str, entity: str, question: str, task: Dict[str, Any]) -> Dict[str, Any]:
        try:
            if source == "open_meteo_geocoding":
                return geocode(entity or question, count=5, language="vi")
            if source == "open_meteo":
                lat, lon = task.get("lat"), task.get("lon")
                coordinate_resolution = None
                if lat is None or lon is None:
                    coordinate_resolution = self._resolve_coordinates(entity)
                    if not coordinate_resolution.get("ok"):
                        return {"ok": False, **coordinate_resolution}
                    lat, lon = coordinate_resolution["latitude"], coordinate_resolution["longitude"]
                result = weather(float(lat), float(lon), 7)
                if result.get("ok") and coordinate_resolution:
                    result["coordinate_resolution"] = coordinate_resolution
                return result
            if source == "open_meteo_air_quality":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None:
                    return {"ok": False, "error": "missing_coordinates"}
                return air_quality(float(lat), float(lon))
            if source == "open_meteo_marine":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None:
                    return {"ok": False, "error": "missing_coordinates"}
                return marine(float(lat), float(lon))
            if source == "openstreetmap":
                return search_place(entity or question, limit=5)
            if source == "osrm":
                coords = task.get("route_coords") or task.get("coords")
                if not coords:
                    return {"ok": False, "error": "missing_route_coords"}
                return route(str(coords), profile=str(task.get("profile") or "driving"))
            if source == "wikidata":
                return wikidata_search(entity or question, limit=5)
            if source == "wikipedia":
                return wikipedia_search(entity or question, lang="vi", limit=5)
            if source == "wikimedia_commons":
                return wikimedia_image_search(entity, limit=5)
            if source == "openverse":
                return openverse_image_search(entity, limit=5)
            if source == "sunrise_sunset":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None:
                    return {"ok": False, "error": "missing_coordinates"}
                return sun_times(float(lat), float(lon), task.get("date"))
            if source == "wikivoyage":
                return wikivoyage_search(entity or question, lang="vi", limit=5)
            if source == "overpass_osm":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None:
                    return {"ok": False, "error": "missing_coordinates"}
                return overpass_tourism(float(lat), float(lon), radius_m=int(task.get("radius_m", 5000)))
            if source == "rest_countries":
                return rest_countries(entity or question)
            if source == "opentripmap":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None:
                    return {"ok": False, "error": "missing_coordinates"}
                return opentripmap_places(float(lat), float(lon), radius=5000)
            if source == "geonames":
                return {"ok": False, "disabled": True, "error": "GEONAMES_USERNAME_NOT_CONFIGURED"}
            return {"ok": False, "disabled": True, "error": "no_connector"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:300]}

    @staticmethod
    def _normalized_claim(source: str, data: Any, domain: str) -> str | None:
        """Return a comparable claim only for provider payloads with a known schema.

        Raw search results and arbitrary JSON are provenance, not factual claims.
        The weather adapter is normalized to a stable forecast envelope; route
        data is reduced to the provider's explicit distance/duration fields.
        """
        import json
        if not isinstance(data, dict):
            return None
        domain = str(domain or "").upper()
        if source == "open_meteo" and domain == "WEATHER":
            daily = data.get("daily")
            if not isinstance(daily, dict):
                return None
            dates = daily.get("time")
            if not isinstance(dates, list) or not dates:
                return None
            forecast = {}
            for key in (
                "weather_code", "temperature_2m_max", "temperature_2m_min",
                "precipitation_probability_max", "wind_speed_10m_max",
            ):
                values = daily.get(key)
                if not isinstance(values, list) or len(values) != len(dates):
                    return None
                forecast[key] = values
            normalized = {
                "timezone": data.get("timezone"),
                "forecast_days": len(dates),
                "daily": {"time": dates, **forecast},
            }
            return json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if source == "osrm" and domain == "ROUTE":
            routes = data.get("routes")
            if not isinstance(routes, list) or not routes or not isinstance(routes[0], dict):
                return None
            route = routes[0]
            distance, duration = route.get("distance"), route.get("duration")
            if not isinstance(distance, (int, float)) or not isinstance(duration, (int, float)):
                return None
            return json.dumps(
                {"distance_m": distance, "duration_seconds": duration},
                sort_keys=True, separators=(",", ":"),
            )
        return None

    @staticmethod
    def _observation(source: str, entity: str, question: str, result: Dict[str, Any],
                     *, domain: str = "GENERAL") -> Dict[str, Any]:
        data = result.get("data")
        claim_value = SourceResearchEngine._normalized_claim(source, data, domain)
        confidence = 0.85 if claim_value is not None else (
            0.65 if source in {"wikipedia", "wikidata", "openstreetmap"} else 0.55
        )
        observation = {
            "claim_key": f"{entity}|{question}",
            "entity": entity,
            "question": question,
            "source": source,
            "value": data,
            "confidence": confidence,
            "attribution": result.get("attribution", ""),
            "raw_provider": source,
            "coordinate_resolution": result.get("coordinate_resolution"),
        }
        if claim_value is not None:
            observation["claim_value"] = claim_value
            observation["normalization"] = "OPEN_METEO_DAILY_FORECAST_V1" if source == "open_meteo" else "OSRM_ROUTE_METRICS_V1"
        return observation
