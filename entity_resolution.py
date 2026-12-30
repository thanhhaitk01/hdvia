"""Entity resolution bridge for HDVIA Knowledge Fusion.

Resolves Vietnamese travel-place mentions across OSM, Wikipedia and Wikidata
without changing the Journey UI or the canonical place names used by the engine.
The resolver is deliberately bounded and deterministic: it prefers explicit
aliases, then provider cross-links, then a small fuzzy token score.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Tuple

from image_entity_resolution import haversine_km


def normalize(text: str) -> str:
    s = unicodedata.normalize("NFD", str(text or "").strip().lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("đ", "d")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def tokens(text: str) -> set[str]:
    return set(normalize(text).split())


# High-value cross-language landmark aliases. This is intentionally small;
# provider results are used to discover additional candidates at runtime.
CROSS_LANGUAGE_ALIASES = {
    "chua cau": ["Japanese Bridge", "Hoi An Japanese Bridge"],
    "chua cau hoi an": ["Japanese Bridge", "Hoi An Japanese Bridge"],
    "cau nhat ban hoi an": ["Japanese Bridge", "Hoi An Japanese Bridge"],
    "japanese bridge": ["Japanese Bridge"],
    "hoi an japanese bridge": ["Japanese Bridge", "Hoi An Japanese Bridge"],
    "thanh dia my son": ["My Son Sanctuary", "My Son"],
    "thanh dia my son hoi an": ["My Son Sanctuary", "My Son"],
    "ba na hills": ["Ba Na Hills", "Bana Hills"],
    "ba na hill": ["Ba Na Hills", "Bana Hills"],
}


VIETNAM_CANONICAL_ALIASES = {
    "phong nha": "Phong Nha - Kẻ Bàng",
    "phong nha ke bang": "Phong Nha - Kẻ Bàng",
    "phong nha kẻ bang": "Phong Nha - Kẻ Bàng",
    "phong nha ke bang national park": "Vườn quốc gia Phong Nha - Kẻ Bàng",
    "vuon quoc gia phong nha ke bang": "Vườn quốc gia Phong Nha - Kẻ Bàng",
}


# Stable canonical names for common Vietnamese tourism entities.  Aliases are
# lookup/display inputs only: they must never create separate visible cards.
# Keep this list conservative; ambiguous names are handled by JourneyIntelligenceEngine.
TOURISM_ENTITY_ALIASES = {
    "ba na": "Bà Nà Hills",
    "ba na hill": "Bà Nà Hills",
    "ba na hills": "Bà Nà Hills",
    "bana": "Bà Nà Hills",
    "bana hill": "Bà Nà Hills",
    "bana hills": "Bà Nà Hills",
    "sun world ba na hills": "Bà Nà Hills",
    "sunworld ba na hills": "Bà Nà Hills",
    "khu du lich ba na": "Bà Nà Hills",
    "khu du lich ba na hills": "Bà Nà Hills",
    "pho co hoi an": "Hội An",
    "thanh pho hoi an": "Hội An",
    "tp hoi an": "Hội An",
    "hoi an city": "Hội An",
    "hoi an ancient town": "Hội An",
    "old town hoi an": "Hội An",
    "chua cau": "Chùa Cầu Hội An",
    "chua cau hoi an": "Chùa Cầu Hội An",
    "cau nhat ban hoi an": "Chùa Cầu Hội An",
    "japanese covered bridge": "Chùa Cầu Hội An",
    "japanese bridge hoi an": "Chùa Cầu Hội An",
    "japanese bridge": "Chùa Cầu Hội An",
    "phong nha": "Phong Nha - Kẻ Bàng",
    "phong nha ke bang": "Phong Nha - Kẻ Bàng",
    "vuon quoc gia phong nha ke bang": "Phong Nha - Kẻ Bàng",
    "phong nha ke bang national park": "Phong Nha - Kẻ Bàng",
    "thanh dia my son": "Mỹ Sơn",
    "my son sanctuary": "Mỹ Sơn",
    "my son": "Mỹ Sơn",
    "san bay da nang": "Đà Nẵng",
    "da nang city": "Đà Nẵng",
    "danang": "Đà Nẵng",
    "tp da nang": "Đà Nẵng",
    "thanh pho da nang": "Đà Nẵng",
    "hue city": "Huế",
    "thanh pho hue": "Huế",
    "tp hue": "Huế",
    "son tra peninsula": "Sơn Trà",
    "son tra ban dao": "Sơn Trà",
}


def canonical_entity_name(name: str) -> str:
    """Return the one display identity used for a known tourism entity."""
    n = normalize(name)
    return TOURISM_ENTITY_ALIASES.get(n) or VIETNAM_CANONICAL_ALIASES.get(n) or str(name or "").strip()


def canonical_place_key(name: str) -> str:
    """Stable entity key: many names/aliases map to one real tourism entity."""
    canonical = canonical_entity_name(name)
    return normalize(canonical).replace(" national park", "").strip()


def _coordinates(row: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    try:
        lat = row.get("lat", row.get("latitude"))
        lon = row.get("lon", row.get("lng", row.get("longitude")))
        if lat is None or lon is None:
            return None
        lat, lon = float(lat), float(lon)
        return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None
    except (TypeError, ValueError):
        return None


def deduplicate_places(places: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Collapse duplicate place cards while retaining the richest record.

    Identity priority: explicit entity/Wikidata id, then canonical Vietnamese
    alias/name, then very-near coordinates. Different named POIs are preserved.
    """
    groups: Dict[str, Dict[str, Any]] = {}
    coords: Dict[str, Tuple[float, float]] = {}
    scoped_names: Dict[str, List[str]] = {}
    order: List[str] = []
    for raw in places or []:
        if not isinstance(raw, dict):
            continue
        row = dict(raw)
        name = str(row.get("name") or row.get("label") or "").strip()
        if not name:
            continue
        entity = row.get("entity_resolution") or {}
        wd = entity.get("wikidata") if isinstance(entity, dict) else {}
        entity_id = (row.get("entity_id") or row.get("wikidata_id") or
                     (wd.get("id") if isinstance(wd, dict) else None))
        canonical = canonical_entity_name(name)
        key = "wd:" + str(entity_id) if entity_id else "name:" + canonical_place_key(canonical)
        c = _coordinates(row)
        if not entity_id:
            peers = scoped_names.setdefault(key, [])
            scope = next((peer for peer in peers if c and peer in coords and
                          haversine_km(*c, *coords[peer]) <= 3), None)
            if scope:
                key = scope
            elif c and peers and all(peer in coords for peer in peers):
                key = f"{key}:{len(peers)}"
                peers.append(key)
            elif not peers:
                peers.append(key)
        if key not in groups:
            groups[key] = row
            if canonical and canonical != name:
                row["canonical_name"] = canonical
                row["name"] = canonical
            order.append(key)
            if c:
                coords[key] = c
        else:
            current = groups[key]
            if c and key not in coords:
                coords[key] = c
            # Merge useful fields without allowing a duplicate to overwrite data.
            for field, value in row.items():
                if value not in (None, "", [], {}) and current.get(field) in (None, "", [], {}):
                    current[field] = value
    return [groups[k] for k in order]


class EntityResolver:
    VERSION = "2.0-entity-resolution-vietnam"

    def __init__(self, adapter):
        self.adapter = adapter

    @staticmethod
    def _rows(result: Dict[str, Any]) -> List[Dict[str, Any]]:
        data = result.get("data") if isinstance(result, dict) else {}
        if not isinstance(data, dict):
            return []
        rows = data.get("search") or data.get("results") or []
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []

    @staticmethod
    def _best(rows: Iterable[Dict[str, Any]], original: str) -> Optional[Dict[str, Any]]:
        q = tokens(original)
        scored=[]
        for row in rows:
            label = row.get("label") or row.get("name") or row.get("title") or ""
            desc = row.get("description") or row.get("snippet") or ""
            hay = tokens(f"{label} {desc}")
            score = len(q & hay)
            desc_n = normalize(desc)
            label_n = normalize(label)
            # For travel-place resolution, geographic entities must outrank
            # same-name non-place entities. This prevents football clubs,
            # companies and organizations from hijacking a destination image.
            if "vietnam" in desc_n: score += 4
            if any(term in desc_n for term in ("city", "capital", "province", "district", "island", "mountain", "national park", "tourist", "destination")):
                score += 3
            if any(term in desc_n for term in ("football club", "football team", "sports club", "company", "organization")):
                score -= 6
            if "vietnam" in label_n: score += 1
            if "hoi an" in desc_n: score += 2
            if "bridge" in normalize(label) and "cau" in q: score += 1
            scored.append((score, row))
        if not scored:
            return None
        scored.sort(key=lambda x: (-x[0], str(x[1].get("id") or x[1].get("pageid") or "")))
        return scored[0][1]

    def resolve(self, name: str, *, wikipedia_vi: Optional[Dict[str, Any]] = None,
                wikipedia_en: Optional[Dict[str, Any]] = None,
                wikidata_direct: Optional[Dict[str, Any]] = None,
                include_live: bool = True) -> Dict[str, Any]:
        original = str(name or "").strip()
        normalized = normalize(original)
        queries: List[Dict[str, str]] = []
        candidates: List[str] = []

        for alias in CROSS_LANGUAGE_ALIASES.get(normalized, []):
            candidates.append(alias)
            queries.append({"query": alias, "reason": "cross_language_alias"})

        # Wikipedia English titles are a strong bridge from local Vietnamese
        # names to Wikidata's English labels.
        for result, reason in ((wikipedia_en, "wikipedia_en_title"), (wikipedia_vi, "wikipedia_vi_title")):
            for row in self._rows(result or {}):
                title = row.get("title") or row.get("name")
                if title and title not in candidates:
                    candidates.append(str(title))
                    queries.append({"query": str(title), "reason": reason})

        if original and original not in candidates:
            candidates.insert(0, original)
            queries.insert(0, {"query": original, "reason": "original"})

        # Try direct provider result first, then bounded candidate queries.
        result_rows=[]
        if wikidata_direct:
            result_rows.extend(self._rows(wikidata_direct))
        used=[]
        for q in candidates[:5] if include_live else []:
            if q in used:
                continue
            used.append(q)
            if q == original and wikidata_direct:
                continue
            try:
                r=self.adapter.wikidata(q, 5)
            except Exception:
                continue
            if isinstance(r, dict) and r.get("ok"):
                result_rows.extend(self._rows(r))

        # Deduplicate by entity id/label.
        seen=set(); unique=[]
        for row in result_rows:
            key=str(row.get("id") or row.get("wikibase_item") or row.get("pageid") or row.get("label") or row.get("title"))
            if key in seen: continue
            seen.add(key); unique.append(row)

        best=self._best(unique, original)
        if best:
            label=best.get("label") or best.get("name") or best.get("title")
            desc=best.get("description") or best.get("snippet")
            return {
                "input": original,
                "normalized": normalized,
                "canonical_name": original,
                "confidence": "HIGH" if (best.get("id") and ("vietnam" in normalize(desc or "") or any(normalize(label or "") == normalize(x) for x in candidates))) else "MEDIUM",
                "resolved_by": next((q["reason"] for q in queries if normalize(q["query"]) == normalize(label or "")), "provider_search"),
                "wikidata": {
                    "id": best.get("id") or best.get("wikibase_item"),
                    "label": label,
                    "description": desc,
                    "match": best.get("match"),
                },
                "queries": queries[:8],
            }

        return {
            "input": original,
            "normalized": normalized,
            "canonical_name": original,
            "confidence": "UNRESOLVED",
            "resolved_by": None,
            "wikidata": None,
            "queries": queries[:8],
        }
