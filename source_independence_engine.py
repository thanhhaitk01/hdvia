"""HDVIA 2.2 source-lineage and independence guard."""
from __future__ import annotations
from typing import Any, Dict, Iterable


class SourceIndependenceEngine:
    VERSION = "2.4.2.4"
    DEFAULT_FAMILIES = {
        # These providers are operated by, or derive from, the same Wikimedia
        # ecosystem. They must not be counted as independent corroboration.
        "wikipedia": "wikimedia",
        "wikimedia_vi": "wikimedia",
        "wikidata": "wikimedia",
        "wikimedia_commons": "wikimedia",
        "wikivoyage": "wikimedia",
        "openverse": "openverse",
        "openstreetmap": "osm",
        "nominatim_osm": "osm",
        "osrm": "osm",
        "open_meteo": "open_meteo",
        "open_meteo_geocoding": "open_meteo",
        "open_meteo_air_quality": "open_meteo",
        "open_meteo_marine": "open_meteo",
        "sunrise_sunset": "sunrise_sunset",
    }

    def family(self, source: str, row: Dict[str, Any] | None = None) -> str:
        key = str(source or "").lower()
        # Canonical mappings for known providers cannot be overridden by
        # caller-supplied metadata; only unknown sources may declare a family.
        if key in self.DEFAULT_FAMILIES:
            return self.DEFAULT_FAMILIES[key]
        metadata = row or {}
        return str(metadata.get("source_family") or key)

    def assess(self, observations: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
        rows = list(observations or [])
        families = {
            self.family(row.get("source", ""), row)
            for row in rows if row.get("source")
        }
        sources = {
            str(row.get("source"))
            for row in rows if row.get("source")
        }
        return {
            "source_count": len(sources),
            "independent_source_families": len(families),
            "families": sorted(families),
            "independent_sources": len(families) >= 2,
        }
