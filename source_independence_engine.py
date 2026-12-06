"""HDVIA 2.2 source-lineage and independence guard."""
from __future__ import annotations
from typing import Any, Dict, Iterable

class SourceIndependenceEngine:
    VERSION = "2.4.2.3"
    DEFAULT_FAMILIES = {
        "wikipedia":"wikimedia", "wikimedia_vi":"wikimedia", "wikidata":"wikimedia",
        "wikimedia_commons":"wikimedia", "wikivoyage":"wikimedia", "openverse":"openverse", "openstreetmap":"osm",
        "unesco":"unesco", "open_data_tourism":"official_tourism", "vietnam_tourism_platform":"official_tourism",
        "nominatim_osm":"osm", "osrm":"osm", "open_meteo":"open_meteo",
        "open_meteo_geocoding":"open_meteo", "open_meteo_air_quality":"open_meteo",
        "open_meteo_marine":"open_meteo", "sunrise_sunset":"sunrise_sunset",
    }
    def family(self, source: str, row: Dict[str, Any] | None = None) -> str:
        r=row or {}; return str(r.get("source_family") or self.DEFAULT_FAMILIES.get(str(source).lower(), str(source).lower()))
    def assess(self, observations: Iterable[Dict[str,Any]]) -> Dict[str,Any]:
        rows=list(observations or []); families={self.family(r.get("source",""),r) for r in rows if r.get("source")}
        sources={str(r.get("source")) for r in rows if r.get("source")}
        return {"source_count":len(sources),"independent_source_families":len(families),"families":sorted(families),"independent_sources":len(families)>=2}
