"""Pixel-verified representative destination media lookup.

Legacy curated photographs remain disabled. A destination image can be returned
only when the media warehouse contains explicit pixel-verification evidence,
a reusable license, and a source page for the exact destination entity.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from media_warehouse import license_reuse_allowed

ROOT = Path(__file__).resolve().parent
MEDIA_INDEX = ROOT / "data" / "warehouse" / "media_index.json"

# No hard-coded legacy images. These aliases are explicit destination-level
# equivalences; substring matching is intentionally not used.
REPRESENTATIVE_MEDIA: dict[str, dict] = {}
DESTINATION_MEDIA_ALIASES = {
    "hoi-an": ("Phố cổ Hội An",),
    "phong-nha": ("Phong Nha", "Phong Nha – Kẻ Bàng"),
}


def _normalize(value: str) -> str:
    text = unicodedata.normalize("NFD", str(value or "").strip().lower())
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = text.replace("đ", "d")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _is_https(value: object) -> bool:
    return str(value or "").strip().lower().startswith("https://")


def _pixel_evidence_is_valid(record: dict) -> bool:
    visual = record.get("visual_verification")
    if not isinstance(visual, dict):
        return False
    observed = visual.get("observed_subjects")
    try:
        score = float(visual.get("score", 0) or 0)
    except (TypeError, ValueError):
        return False
    return (
        record.get("verified") is True
        and record.get("status") == "PIXEL_VERIFIED"
        and record.get("image_status") == "PIXEL_VERIFIED"
        and visual.get("status") == "VERIFIED"
        and score >= 85
        and str(visual.get("verdict") or "").upper() == "MATCH"
        and isinstance(observed, list)
        and any(str(item).strip() for item in observed)
        and not visual.get("contradictions")
    )


def media_for_slug(slug: str) -> dict:
    """Return the best verified, reusable image for an exact destination alias."""
    key = str(slug or "").strip().lower()
    if not key:
        return {}
    try:
        from destination_catalog import BY_SLUG

        destination = BY_SLUG.get(key)
        if not destination:
            return {}
        accepted_names = {_normalize(destination.get("name", ""))}
        accepted_names.update(_normalize(item) for item in DESTINATION_MEDIA_ALIASES.get(key, ()))
        data = json.loads(MEDIA_INDEX.read_text(encoding="utf-8"))
        records = data.get("records", []) if isinstance(data, dict) else []
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(records, list):
        return {}

    eligible = []
    for record in records:
        if not isinstance(record, dict):
            continue
        if _normalize(record.get("entity_name", "")) not in accepted_names:
            continue
        if not _pixel_evidence_is_valid(record):
            continue
        if not _is_https(record.get("url")) or not _is_https(record.get("source_url")):
            continue
        if not license_reuse_allowed(record.get("license")):
            continue
        try:
            score = float(record.get("score", 0) or 0)
        except (TypeError, ValueError):
            score = 0.0
        eligible.append((score, str(record.get("retrieved_at") or ""), record))

    if not eligible:
        return {}
    eligible.sort(key=lambda item: (item[0], item[1]), reverse=True)
    record = eligible[0][2]
    return {
        "image_url": record.get("url"),
        "source_url": record.get("source_url"),
        "source": record.get("source") or "",
        "source_label": {
            "wikidata_p18": "Wikimedia Commons",
            "commons_search": "Wikimedia Commons",
            "commons_geosearch": "Wikimedia Commons",
            "openverse": "Openverse",
            "official_source": "Nguồn chính thức",
        }.get(str(record.get("source") or ""), "Nguồn đã xác minh"),
        "license": record.get("license"),
        "artist": record.get("artist") or "",
        "title": record.get("title") or "",
        "entity_name": record.get("entity_name") or "",
        "media_id": record.get("media_id") or "",
        "verified": True,
        "image_status": "PIXEL_VERIFIED",
        "status": "PIXEL_VERIFIED",
        "visual_verification": record.get("visual_verification"),
        "verification_source": "MEDIA_WAREHOUSE_PIXEL_EVIDENCE",
    }
