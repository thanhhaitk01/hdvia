"""HDVIA 2.2 bounded autonomous discovery of external tourism data sources.

Discovery never promotes an arbitrary URL into a trusted source. It can only
activate providers that have a known adapter and an explicit source-registry
entry; unknown candidates are staged for review.
"""
from __future__ import annotations
from typing import Any, Dict, List
from source_registry import SOURCES

class SourceAutoDiscoveryEngine:
    VERSION = "2.4.2.3"
    def __init__(self, collector=None):
        self.collector = collector

    def discover(self, reference_urls=()) -> Dict[str, Any]:
        known = set(SOURCES)
        connected = set()
        if self.collector is not None and hasattr(self.collector, "connector_manager"):
            connected = set(self.collector.connector_manager.CONNECTED)
        # These are safe, read-only public providers already backed by adapters.
        adapter_backed = {
            "wikipedia", "wikidata", "wikimedia_commons", "openverse",
            "open_meteo", "open_meteo_geocoding", "open_meteo_air_quality",
            "open_meteo_marine", "nominatim_osm", "openstreetmap", "osrm",
            "sunrise_sunset", "opentripmap", "overpass_osm", "rest_countries",
            "wikivoyage",
        }
        missing_connectors = sorted((known & adapter_backed) - connected)
        candidates = [
            {"id": "wikivoyage", "domain": "TOURISM", "status": "READY_FOR_CONNECTOR", "reason": "Wikimedia tourism knowledge"},
            {"id": "overpass_osm", "domain": "TOURISM", "status": "READY_FOR_CONNECTOR", "reason": "Detailed OSM POI/query access"},
            {"id": "rest_countries", "domain": "GEOGRAPHY", "status": "READY_FOR_CONNECTOR", "reason": "Country/region normalization"},
        ]
        from source_reference_catalog import reference_candidates
        references = reference_candidates(reference_urls)
        return {
            "ok": True, "version": self.VERSION,
            "reference_candidates": references,
            "reference_candidate_count": len(references),
            "new_automatic_connectors": 0,
            "registered_sources": len(known),
            "connected_sources": sorted(connected),
            "missing_known_connectors": missing_connectors,
            "review_candidates": candidates,
            "policy": "AUTO_REGISTER_ONLY_KNOWN_ADAPTER_BACKED_SOURCES; UNKNOWN_SOURCES_REQUIRE_REVIEW",
        }
