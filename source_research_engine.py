"""HDVIA BETA 2.1 lightweight source collector.

Turns a Research Task into bounded observations using existing public API
helpers. It deliberately returns observations only; Validation/Memory decide
what becomes knowledge.
"""
from __future__ import annotations
from typing import Any, Dict, List
from public_apis import (
    geocode, search_place, wikipedia_search, wikidata_search, wikivoyage_search,
    overpass_tourism, rest_countries, wikimedia_image_search, openverse_image_search,
    weather, opentripmap_places, route, air_quality, marine, sun_times
)
from source_registry import source_keys_for, status as registry_status
from source_independence_engine import SourceIndependenceEngine
from universal_connector_manager import UniversalConnectorManager

VERSION = "2.4.1"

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
        skipped=[]
        excluded_sources = {
            str(x).strip().lower()
            for x in (task.get("excluded_sources") or [])
            if str(x).strip()
        }
        excluded_families = {
            str(x).strip().lower()
            for x in (task.get("excluded_source_families") or [])
            if str(x).strip()
        }
        independence = SourceIndependenceEngine()
        for source in source_keys_for(domain, configured_only=False):
            family = independence.family(source).lower()
            if source.lower() in excluded_sources:
                skipped.append({"source":source,"reason":"EXCLUDED_PREVIOUS_SOURCE"})
                continue
            if family in excluded_families:
                skipped.append({"source":source,"reason":"EXCLUDED_PREVIOUS_SOURCE_FAMILY","source_family":family})
                continue
            if not self.connector_manager.can_collect(source):
                skipped.append({"source":source,"reason":"NO_CONNECTOR"})
                continue
            if len(observations) >= max(1,int(limit)): break
            result = self._call(source, entity, question, task)
            source_results.append({"source": source, "ok": bool(result.get("ok")), "result": result})
            if result.get("ok"):
                observations.append(self._observation(source, entity, question, result))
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

    def _call(self, source: str, entity: str, question: str, task: Dict[str, Any]) -> Dict[str, Any]:
        try:
            # Adaptive follow-ups must search with the contextual verification
            # question, not only the original entity. Otherwise every follow-up
            # silently re-runs the same entity lookup and loses the new claim.
            strategy = str(task.get("research_strategy") or "").upper()
            search_seed = question if strategy in {"INDEPENDENT_SOURCE_REQUIRED", "CLAIM_DETAIL_CHECK"} else (entity or question)
            if source == "open_meteo_geocoding":
                return geocode(search_seed, count=5, language="vi")
            if source == "open_meteo":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None: return {"ok": False, "error": "missing_coordinates"}
                return weather(float(lat), float(lon), 7)
            if source == "open_meteo_air_quality":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None: return {"ok": False, "error": "missing_coordinates"}
                return air_quality(float(lat), float(lon))
            if source == "open_meteo_marine":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None: return {"ok": False, "error": "missing_coordinates"}
                return marine(float(lat), float(lon))
            if source == "openstreetmap": return search_place(search_seed, limit=5)
            if source == "osrm":
                coords = task.get("route_coords") or task.get("coords")
                if not coords: return {"ok": False, "error": "missing_route_coords"}
                return route(str(coords), profile=str(task.get("profile") or "driving"))
            if source == "wikidata": return wikidata_search(search_seed, limit=5)
            if source == "wikipedia": return wikipedia_search(search_seed, lang="vi", limit=5)
            if source == "wikimedia_commons": return wikimedia_image_search(entity, limit=5)
            if source == "openverse": return openverse_image_search(entity, limit=5)
            if source == "sunrise_sunset":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None: return {"ok": False, "error": "missing_coordinates"}
                return sun_times(float(lat), float(lon), task.get("date"))
            if source == "wikivoyage": return wikivoyage_search(search_seed, lang="vi", limit=5)
            if source == "overpass_osm":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None: return {"ok": False, "error": "missing_coordinates"}
                return overpass_tourism(float(lat), float(lon), radius_m=int(task.get("radius_m", 5000)))
            if source == "rest_countries": return rest_countries(search_seed)
            if source == "opentripmap":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None: return {"ok": False, "error": "missing_coordinates"}
                return opentripmap_places(float(lat), float(lon), radius=5000)
            if source == "geonames": return {"ok": False, "disabled": True, "error": "GEONAMES_USERNAME_NOT_CONFIGURED"}
            return {"ok": False, "disabled": True, "error": "no_connector"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:300]}

    @staticmethod
    def _observation(source: str, entity: str, question: str, result: Dict[str, Any]) -> Dict[str, Any]:
        data = result.get("data")
        return {"claim_key": f"{entity}|{question}", "entity": entity, "question": question,
                "source": source, "value": data, "confidence": 0.65 if source in {"wikipedia","wikidata","openstreetmap"} else 0.55,
                "attribution": result.get("attribution", ""), "raw_provider": source}
