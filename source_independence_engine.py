"""HDVIA 2.2 source-lineage and independence guard."""
from __future__ import annotations
from typing import Any, Dict, Iterable

class SourceIndependenceEngine:
    VERSION = "2.4.2.4"
    DEFAULT_FAMILIES = {
        "unesco_world_heritage_list":"unesco", "vietnam_tourism_database":"official_tourism",
        "wikipedia":"wikimedia", "wikimedia_vi":"wikimedia", "wikidata":"wikimedia",
        "wikimedia_commons":"wikimedia", "wikivoyage":"wikimedia", "openverse":"openverse", "openstreetmap":"osm",
        "unesco":"unesco", "open_data_tourism":"official_tourism", "vietnam_tourism_platform":"official_tourism",
        "nominatim_osm":"osm", "osrm":"osm", "overpass_osm":"osm", "open_meteo":"open_meteo",
        "open_meteo_geocoding":"open_meteo", "open_meteo_air_quality":"open_meteo",
        "open_meteo_marine":"open_meteo", "sunrise_sunset":"sunrise_sunset",
    }
    def family(self, source: str, row: Dict[str, Any] | None = None) -> str:
        # A provider observation must never override its registered lineage.
        # Unknown/manual sources retain their legacy labels for review; this
        # function alone does not authenticate a source or approve publication.
        key = str(source or "").strip().lower()
        if key in self.DEFAULT_FAMILIES:
            return self.DEFAULT_FAMILIES[key]
        from source_registry import SOURCES
        if key in SOURCES:
            # Static registry lineage, never caller-supplied observation data.
            # Several official portals share a publisher; do not treat them
            # as independent merely because their connector IDs differ.
            return str(SOURCES[key].get("source_family") or key).strip().lower()
        r = row or {}
        return str(r.get("source_family") or key).strip().lower()
    def automatic_family(self, source: str) -> str:
        """Only registered, automatic evidence sources count toward verification."""
        from source_registry import SOURCES
        key = str(source or "").strip().lower()
        meta = SOURCES.get(key, {})
        if (meta.get("policy") not in {"ALLOWED_AUTO", "ALLOWED_WITH_LIMITS"}
                or meta.get("kind") == "OFFICIAL_SEARCH_API"):
            return ""
        return self.family(key)

    def assess(self, observations: Iterable[Dict[str,Any]]) -> Dict[str,Any]:
        observed = {str(r["source"]).strip().lower() for r in (observations or [])
                    if isinstance(r, dict) and r.get("source")}
        eligible = {source: self.automatic_family(source) for source in observed}
        families = {family for family in eligible.values() if family}
        sources = {source for source, family in eligible.items() if family}
        return {"source_count":len(sources), "observed_source_count":len(observed),
                "ignored_source_count":len(observed - sources),
                "independent_source_families":len(families),"families":sorted(families),
                "independent_sources":len(families)>=2}
