"""HDVIA 2.2 source-lineage and independence guard."""
from __future__ import annotations
from typing import Any, Dict, Iterable
from urllib.parse import unquote, urlsplit
import re


# Correlation only. Never rewrite a fetch URL, citation or approval key.
_TRACKING_FIELDS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "gclid", "fbclid",
})


def _document_key(value):
    """Ignore fragments, default HTTPS port and known tracking fields."""
    from knowledge_claims import public_source_url
    if not public_source_url(value):
        return None
    url = urlsplit(value)
    # Decode names only for this check. Keep other fields byte-for-byte,
    # including repeated selectors, empty values, case and order.
    query = "&".join(
        field for field in url.query.split("&")
        if unquote(field.partition("=")[0]).lower() not in _TRACKING_FIELDS
    )
    return (url.hostname.casefold(), url.path or "/", query)

def _document_keys(row):
    """Exact URL and whole-document digest are correlation signals only.

    A claimed hash can reduce independence, never grant it. Do not compare
    extracted claim text or excerpt fingerprints as if they were documents.
    """
    keys = {_document_key(row.get(field)) for field in ("url", "source_url")}
    value = row.get("value")
    for digest in (row.get("raw_document_sha256"),
                   value.get("raw_document_sha256") if isinstance(value, dict) else None):
        if isinstance(digest, str) and re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            keys.add(("whole-document-sha256", digest.lower()))
    return keys - {None}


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
        from source_registry import SOURCES, allowed_for_auto
        key = str(source or "").strip().lower()
        if (key not in SOURCES or not allowed_for_auto(key)
                or SOURCES[key].get("kind") == "OFFICIAL_SEARCH_API"):
            return ""
        return self.family(key)

    def assess(self, observations: Iterable[Dict[str,Any]]) -> Dict[str,Any]:
        rows = [r for r in (observations or []) if isinstance(r, dict) and r.get("source")]
        observed = {str(r["source"]).strip().lower() for r in rows}
        eligible = {source: self.automatic_family(source) for source in observed}
        families = {family for family in eligible.values() if family}
        sources = {source for source, family in eligible.items() if family}
        # Correlated evidence cannot supply a second independent vote. Merge
        # registered families that point to the very same document (including
        # transitive aliases). Missing locators do not imply equivalence.
        parent = {family: family for family in families}
        def root(family):
            while parent[family] != family:
                parent[family] = parent[parent[family]]
                family = parent[family]
            return family
        documents = {}
        for row in rows:
            family = eligible.get(str(row["source"]).strip().lower())
            if not family:
                continue
            for key in _document_keys(row):
                previous = documents.setdefault(key, family)
                a, b = root(previous), root(family)
                if a != b:
                    parent[max(a, b)] = min(a, b)
        independent = len({root(family) for family in families})
        return {"source_count":len(sources), "observed_source_count":len(observed),
                "ignored_source_count":len(observed - sources),
                "independent_source_families":independent, "families":sorted(families),
                "registered_source_family_count":len(families),
                "correlated_family_count":len(families)-independent,
                "independent_sources":independent>=2}
