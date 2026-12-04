""""HDVIA BETA 2.1 lightweight source collector.

Turns a Research Task into bounded observations using existing public API
helpers. It deliberately returns observations only; Validation/Memory decide
what becomes knowledge.
"""
from __future__ import annotations
from typing import Any, Dict, List
from source_registry import SOURCES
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
        preferred_source = str(task.get("preferred_source") or "").strip().lower()
        preferred_family = str(task.get("preferred_source_family") or "").strip().lower()
        preferred_claim_fields = {
            str(x).strip().lower()
            for x in (task.get("preferred_claim_fields") or [])
            if str(x).strip()
        }
        source_candidates = source_keys_for(domain, configured_only=False)
        # Prefer a provider whose data type matches the actual factual question,
        # not merely the broad domain. This is especially important for ROUTE,
        # FOOD and WEATHER where a high-trust geocoder/POI source can otherwise
        # consume the bounded observation slots before the specialist provider.
        question_lower = question.lower()
        semantic_provider_order = []
        if domain == "ROUTE" or any(token in question_lower for token in (
            "khoảng bao xa", "bao xa", "quãng đường", "thời gian di chuyển",
            "đi từ", "từ huế", "từ đà nẵng"
        )):
            semantic_provider_order = ["osrm", "nominatim_osm", "openstreetmap"]
        elif domain == "FOOD" or any(token in question_lower for token in (
            "món", "ẩm thực", "nguồn gốc", "đặc điểm địa phương"
        )):
            semantic_provider_order = ["wikipedia", "wikivoyage", "openstreetmap"]
        elif domain in {"HISTORY", "CULTURE", "ARCHITECTURE"}:
            semantic_provider_order = ["wikipedia", "wikidata", "wikivoyage", "openstreetmap"]
        elif domain == "WEATHER" or any(token in question_lower for token in (
            "thời tiết", "dự báo", "nhiệt độ", "mưa", "gió"
        )):
            semantic_provider_order = ["open_meteo", "open_meteo_air_quality", "open_meteo_marine"]
        elif domain == "MEDIA":
            semantic_provider_order = ["openverse", "wikimedia_commons"]
        elif domain in {"TOURISM", "SERVICE"}:
            semantic_provider_order = ["wikipedia", "wikivoyage", "openstreetmap", "overpass_osm"]

        if semantic_provider_order:
            source_candidates = semantic_provider_order + [
                source for source in source_candidates if source not in semantic_provider_order
            ]
        # When a follow-up names required atomic fields, prefer providers that
        # can actually produce those fields. This prevents a generic discovery
        # source from consuming the only observation slot.
        claim_field_provider_order = {
            "GEOGRAPHY": {
                "coordinates": ["open_meteo_geocoding", "nominatim_osm", "openstreetmap"],
                "admin_unit": ["open_meteo_geocoding", "nominatim_osm", "openstreetmap"],
                "name": ["wikipedia", "wikidata", "open_meteo_geocoding", "openstreetmap"],
                "entity_id": ["wikidata"],
            },
            "HISTORY": {"name": ["wikipedia", "wikidata"], "entity_id": ["wikidata"]},
            "CULTURE": {"name": ["wikipedia", "wikidata"], "description": ["wikidata"]},
            "FOOD": {"name": ["wikipedia", "wikivoyage"]},
            "ROUTE": {
                "distance": ["osrm"],
                "travel_time": ["osrm"],
                "route": ["osrm"],
                "coordinates": ["nominatim_osm", "openstreetmap"],
            },
            "WEATHER": {
                "weather": ["open_meteo"],
                "forecast": ["open_meteo"],
            },
            "MEDIA": {"image_reference": ["openverse", "wikimedia_commons"]},
        }
        if preferred_claim_fields:
            preferred_capable = []
            for field in sorted(preferred_claim_fields):
                for source in claim_field_provider_order.get(domain, {}).get(field, []):
                    if source not in preferred_capable and source in source_candidates:
                        preferred_capable.append(source)
            source_candidates = preferred_capable + [
                source for source in source_candidates if source not in preferred_capable
            ]
        if preferred_source:
            source_candidates = [preferred_source] + [
                source for source in source_candidates if source != preferred_source
            ]
        for source in source_candidates:
            family = independence.family(source).lower()
            if preferred_family and source != preferred_source and family == preferred_family:
                skipped.append({"source":source,"reason":"PREFERRED_FAMILY_ALREADY_TARGETED","source_family":family})
                continue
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
                observation = self._observation(source, entity, question, result)
                atomic_fields = {
                    str(x.get("claim_field")).strip().lower()
                    for x in observation.get("atomic_claims", [])
                    if isinstance(x, dict) and str(x.get("claim_field") or "").strip()
                }
                if preferred_claim_fields and not (atomic_fields & preferred_claim_fields):
                    skipped.append({
                        "source": source,
                        "reason": "NO_PREFERRED_CLAIM_FIELDS",
                        "preferred_claim_fields": sorted(preferred_claim_fields),
                        "observed_claim_fields": sorted(atomic_fields),
                    })
                    continue
                observations.append(observation)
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
            "preferred_claim_fields": sorted(preferred_claim_fields),
        }

    @staticmethod
    def _route_coords_from_question(question: str, origin: str = "") -> str:
        """Resolve a simple 'Từ A đến B' route question into OSRM coordinates."""
        import re
        text = str(question or "").strip()
        match = re.search(r"từ\s+(.+?)\s+đến\s+(.+?)(?:\s+(?:khoảng|bao|và|là|trong|bằng)|[?.!,]|$)", text, re.IGNORECASE)
        if not match:
            return ""
        start = str(match.group(1)).strip()
        end = str(match.group(2)).strip()
        if origin and start.lower() != str(origin).strip().lower():
            start = str(origin).strip()
        def first_coordinate(name: str):
            result = geocode(name, count=3, language="vi")
            data = result.get("data") if isinstance(result, dict) else None
            items = data.get("results") if isinstance(data, dict) else None
            if not isinstance(items, list) or not items:
                return None
            item = items[0]
            try:
                return float(item["longitude"]), float(item["latitude"])
            except (KeyError, TypeError, ValueError):
                return None
        a = first_coordinate(start)
        b = first_coordinate(end)
        if not a or not b:
            return ""
        return f"{a[0]},{a[1]};{b[0]},{b[1]}"
    
    @staticmethod
    def _search_seed(source: str, entity: str, question: str, task: Dict[str, Any]) -> str:
        """Build a source-appropriate query without losing the claim context.

        Entity/geocoding providers work best with the canonical entity name,
        while text-oriented knowledge sources benefit from the focused suffix
        generated by AdaptiveResearchEngine (the part after the long dash).
        """
        strategy = str(task.get("research_strategy") or "").upper()
        if strategy not in {"INDEPENDENT_SOURCE_REQUIRED", "CLAIM_DETAIL_CHECK"}:
            return entity or question
        entity = str(entity or "").strip()
        question = str(question or "").strip()
        if not entity:
            return question
        if source in {"open_meteo_geocoding", "openstreetmap", "wikidata", "rest_countries"}:
            return entity
        # Text-oriented providers need the factual topic from the root
        # question as well as the follow-up focus. Using only the suffix after
        # the contextual dash loses the claim being checked.
        # Keep the full contextual question, but anchor it to the canonical entity.
        if question:
            return f"{entity} {question}".strip()
        return entity

    def _call(self, source: str, entity: str, question: str, task: Dict[str, Any]) -> Dict[str, Any]:
        try:
            search_seed = self._search_seed(source, entity, question, task)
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
                if not coords:
                    coords = self._route_coords_from_question(question, entity)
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
    def _atomic_claims(source: str, entity: str, data: Any) -> List[Dict[str, Any]]:
        """Extract only stable, cross-source factual fields from provider envelopes.

        Raw API dictionaries are discovery payloads, not atomic claims. These
        normalized fields let independent providers corroborate the same fact
        without pretending unrelated JSON shapes are equivalent.
        """
        claims: List[Dict[str, Any]] = []
        def add(field: str, value: Any) -> None:
            if value in (None, ""):
                return
            if isinstance(value, (dict, list)):
                return
            claims.append({
                "claim_key": f"{entity}|{field}",
                "claim_field": field,
                "claim_value": value,
            })

        items = data if isinstance(data, list) else []
        if isinstance(data, dict):
            if isinstance(data.get("results"), list):
                items = data["results"]
            elif isinstance(data.get("query"), dict):
                q = data["query"]
                if isinstance(q.get("search"), list):
                    items = q["search"]
            elif isinstance(data.get("search"), list):
                items = data["search"]
            elif isinstance(data.get("entities"), dict):
                items = list(data["entities"].values())

        # Prefer the provider result that actually matches the canonical entity.
        # Broad text/geocoding APIs often return several nearby or similarly named
        # places; blindly taking the first result creates false cross-source conflicts.
        import unicodedata
        def comparable_text(value: Any) -> str:
            text = " ".join(str(value or "").lower().split())
            return "".join(
                ch for ch in unicodedata.normalize("NFD", text)
                if unicodedata.category(ch) != "Mn"
            )
        entity_norm = comparable_text(entity)
        def item_score(item: Dict[str, Any]) -> int:
            if not isinstance(item, dict):
                return -1
            candidates = [item.get("name"), item.get("title"), item.get("label"), item.get("display_name")]
            score = 0
            for candidate in candidates:
                value = comparable_text(candidate)
                if not value:
                    continue
                if value == entity_norm:
                    score = max(score, 100)
                elif entity_norm and (entity_norm in value or value in entity_norm):
                    score = max(score, 80)
            return score
        best_score = max((item_score(item) for item in items), default=-1)
        # A fuzzy provider response that does not actually match the canonical
        # entity is not evidence. Keeping its coordinates/admin fields would
        # turn an unrelated place into a false cross-provider conflict.
        if items and best_score < 80 and source in {"openstreetmap", "nominatim_osm", "open_meteo_geocoding"}:
            return claims
        first = max(items, key=item_score) if items else (data if isinstance(data, dict) else {})
        if source in {"openstreetmap", "nominatim_osm"}:
            lat, lon = first.get("lat"), first.get("lon")
            if lat is not None and lon is not None:
                add("coordinates", f"{float(lat):.6f},{float(lon):.6f}")
            add("name", first.get("name") or first.get("display_name"))
            address = first.get("address") or {}
            if isinstance(address, dict):
                admin = next((address.get(k) for k in
                              ("city","town","municipality","county","state_district","state","province")
                              if address.get(k)), None)
                add("admin_unit", admin)
        elif source == "open_meteo_geocoding":
            lat, lon = first.get("latitude"), first.get("longitude")
            if lat is not None and lon is not None:
                add("coordinates", f"{float(lat):.6f},{float(lon):.6f}")
            add("name", first.get("name"))
            add("admin_unit", first.get("admin1") or first.get("admin2"))
        elif source in {"wikipedia", "wikivoyage"}:
            add("name", first.get("title"))
        elif source == "wikidata":
            add("name", first.get("label"))
            add("entity_id", first.get("id"))
            # Free-text descriptions are provider-specific prose and are not
            # stable atomic claims; keep them in the raw payload for provenance
            # but never use them to create factual conflicts.
        elif source == "osrm":
            if isinstance(data, dict):
                routes = data.get("routes") or []
                if isinstance(routes, list) and routes:
                    route = routes[0] if isinstance(routes[0], dict) else {}
                    add("distance", route.get("distance"))
                    add("travel_time", route.get("duration"))
                    add("route", route.get("geometry"))
        elif source in {"open_meteo", "open_meteo_air_quality", "open_meteo_marine"}:
            if isinstance(data, dict):
                add("weather", data.get("current") or data.get("current_weather"))
                add("forecast", data.get("daily"))
        elif source == "rest_countries":
            add("name", first.get("name") if isinstance(first.get("name"), str) else None)
        return claims

    @classmethod
    def _observation(cls, source: str, entity: str, question: str, result: Dict[str, Any]) -> Dict[str, Any]:
        data = result.get("data")
        # Registry trust is a prior, never a substitute for independent evidence.
        confidence = float((SOURCES.get(source) or {}).get("trust", 0.55))
        return {
            "claim_key": f"{entity}|{question}",
            "entity": entity,
            "question": question,
            "source": source,
            "value": data,
            "confidence": confidence,
            "source_trust": confidence,
            "attribution": result.get("attribution", ""),
            "raw_provider": source,
            "atomic_claims": [
                dict(claim, confidence=confidence, source=source, attribution=result.get("attribution", ""),
                     raw_provider=source)
                for claim in cls._atomic_claims(source, entity, data)
            ],
        }
