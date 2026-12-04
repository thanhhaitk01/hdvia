"""HDVIA Continuous Knowledge & Media Learning Engine.

Bounded, provenance-first pipeline:
external evidence -> candidate -> normalized reference -> change detection
-> warehouse sync.  It never overwrites curated records and never fabricates
facts.  Trusted open-source observations may be marked ACTIVE_REFERENCE so
Journey/AI can use them while retaining explicit provenance and review state.
"""
from __future__ import annotations
import hashlib, json, os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable

from media_warehouse import license_reuse_allowed

ROOT = Path(__file__).resolve().parent
ACQ = ROOT / "data" / "acquisition"
WH = ROOT / "data" / "warehouse"
CANDIDATES = ACQ / "candidates.json"
SMART = WH / "smart_knowledge_cache.json"
MEDIA = WH / "media_index.json"
AUTO_SEED = WH / "auto_seed.json"
STATE = ACQ / "continuous_knowledge_media_state.json"

LEGACY_KINDS = ("destinations", "knowledge", "guide_scripts", "experiences", "media")
CORE_KINDS = ("administrative", "destinations", "knowledge", "experiences", "weather_risk", "journeys", "market", "lineage")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def load(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def fp(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]


def slug(value: str) -> str:
    import re, unicodedata
    s = unicodedata.normalize("NFKD", str(value or "").lower().strip())
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).replace("đ", "d")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:90] or "record"


def _source_score(source_id: str) -> float:
    # Mirrors the source policy registry without importing network-facing code.
    return {
        "wikidata": .96, "wikimedia_vi": .92, "wikimedia_commons": .94,
        "openverse": .90, "nominatim_osm": .90,
    }.get(str(source_id), .50)


def _quality_for_candidate(rec: Dict[str, Any]) -> tuple[bool, str, float]:
    source = str(rec.get("source_id") or "")
    content = str(rec.get("content") or "").strip()
    score = _source_score(source)
    if source in {"wikimedia_vi", "wikidata", "nominatim_osm"} and len(content) >= 80 and score >= .90:
        return True, "AUTO_SELECTED_OPEN_SOURCE", score
    return False, "REVIEW_REQUIRED", score


def candidate_to_knowledge(rec: Dict[str, Any]) -> Dict[str, Any] | None:
    ok, reason, score = _quality_for_candidate(rec)
    if not ok:
        return None
    title = str(rec.get("title") or rec.get("target") or "").strip()
    place = str(rec.get("target") or title).strip()
    content = str(rec.get("content") or "").strip()[:12000]
    rid = "kn:auto:" + fp({"source": rec.get("source"), "title": title, "content": content})
    return {
        "knowledge_id": rid,
        "title": title,
        "place": place,
        "topic": "external_knowledge",
        "content": content,
        "source": rec.get("source") or rec.get("source_id"),
        "source_id": rec.get("source_id"),
        "attribution": rec.get("attribution", ""),
        "license": rec.get("license", ""),
        "confidence": score,
        "evidence_status": reason,
        "publication_policy": "ACTIVE_REFERENCE; human review can promote/override",
        "status": "ACTIVE",
        "collected_at": rec.get("collected_at") or now(),
        "updated_at": now(),
    }


def smart_to_knowledge(profile: Dict[str, Any]) -> list[Dict[str, Any]]:
    out = []
    for block in profile.get("knowledge_blocks") or []:
        extract = str(block.get("extract") or "").strip()
        title = str(block.get("title") or profile.get("name") or "").strip()
        if len(extract) < 80 or not title:
            continue
        source = str(block.get("url") or block.get("source") or "").strip()
        rid = "kn:auto:" + fp({"source": source, "title": title, "extract": extract})
        out.append({
            "knowledge_id": rid, "title": title, "place": profile.get("name", ""),
            "topic": block.get("domain", "GENERAL"), "content": extract,
            "source": source, "source_id": str(block.get("source") or ""),
            "confidence": float(profile.get("source_count", 0) >= 2) * .90,
            "evidence_status": "AUTO_SELECTED_REFERENCE",
            "publication_policy": "ACTIVE_REFERENCE; human review can promote/override",
            "status": "ACTIVE", "collected_at": profile.get("acquired_at") or now(), "updated_at": now(),
        })
    return out


def media_to_legacy(record: Dict[str, Any]) -> Dict[str, Any]:
    visual = record.get("visual_verification") or {}
    observed = visual.get("observed_subjects")
    try:
        visual_score = float(visual.get("score", 0) or 0)
    except (TypeError, ValueError):
        visual_score = -1
    rights_verified = (
        license_reuse_allowed(record.get("license"))
        and str(record.get("url") or "").lower().startswith("https://")
        and str(record.get("source_url") or "").lower().startswith("https://")
    )
    pixel_verified = (
        record.get("image_status") == "PIXEL_VERIFIED"
        and visual.get("status") == "VERIFIED"
        and visual_score >= 85
        and str(visual.get("verdict") or "").upper() == "MATCH"
        and isinstance(observed, list)
        and any(str(x).strip() for x in observed)
        and not visual.get("contradictions")
        and rights_verified
    )
    return {
        "title": record.get("title") or record.get("entity_name") or "Hình ảnh điểm đến",
        "place": record.get("entity_name") or "",
        "url": record.get("url") or "",
        "caption": record.get("description") or "",
        "source": record.get("source_url") or record.get("source") or "",
        "license": record.get("license") or "",
        "rights_verified": rights_verified,
        "status": "ACTIVE" if record.get("verified") and pixel_verified else "REFERENCE",
        "image_status": record.get("image_status") or "LEGACY_UNVERIFIED",
        "visual_verification": visual,
        "verified": bool(record.get("verified") and pixel_verified and rights_verified),
        "media_id": record.get("media_id"), "confidence": record.get("confidence"),
        "evidence": record.get("evidence") or {}, "updated_at": record.get("retrieved_at") or now(),
    }


def merge_by_id(existing: list[dict], incoming: Iterable[dict], id_field: str) -> tuple[list[dict], int]:
    idx = {str(x.get(id_field)): x for x in existing if x.get(id_field)}
    changed = 0
    for item in incoming:
        rid = str(item.get(id_field) or "")
        if not rid:
            continue
        old = idx.get(rid)
        if old != item:
            idx[rid] = item
            changed += 1
    return list(idx.values()), changed


def run_once() -> Dict[str, Any]:
    candidates = load(CANDIDATES, {"records": []}).get("records", [])
    smart = load(SMART, {"profiles": {}}).get("profiles", {})
    media = load(MEDIA, {"records": []}).get("records", [])
    seed = load(AUTO_SEED, {})
    legacy = {k: list(seed.get("legacy", {}).get(k, [])) for k in LEGACY_KINDS}
    core = {k: list(seed.get("core", {}).get(k, [])) for k in CORE_KINDS}

    selected = []
    rejected = 0
    for rec in candidates:
        item = candidate_to_knowledge(rec)
        if item:
            selected.append(item)
        else:
            rejected += 1
    for profile in smart.values():
        selected.extend(smart_to_knowledge(profile))

    legacy["knowledge"], knowledge_changed = merge_by_id(legacy["knowledge"], selected, "knowledge_id")
    legacy["media"], media_changed = merge_by_id(legacy["media"], [media_to_legacy(x) for x in media], "media_id")

    # Mirror active reference knowledge into the linked 8-domain core.
    core_items = []
    for item in selected:
        core_items.append({
            "knowledge_id": item["knowledge_id"], "destination_id": "dst:" + slug(item.get("place")),
            "admin_id": "", "title": item["title"], "place": item.get("place"),
            "topic": item.get("topic"), "content": item["content"], "source": item.get("source"),
            "confidence": item.get("confidence"), "evidence_status": item.get("evidence_status"),
            "status": "ACTIVE", "updated_at": item.get("updated_at") or now(),
        })
    core["knowledge"], core_changed = merge_by_id(core["knowledge"], core_items, "knowledge_id")

    lineage = []
    for item in selected:
        lineage.append({
            "lineage_id": "lin:" + item["knowledge_id"], "record_ref": "knowledge:" + item["knowledge_id"],
            "source": item.get("source", ""), "source_type": item.get("source_id", "external"),
            "collected_at": item.get("collected_at") or now(), "confidence": item.get("confidence", 0),
            "license": item.get("license", ""), "status": "ACTIVE",
        })
    core["lineage"], lineage_changed = merge_by_id(core["lineage"], lineage, "lineage_id")

    state = load(STATE, {"version": "1.0", "fingerprints": {}})
    previous = state.get("fingerprints", {})
    current = {}
    changed = 0
    for kind, rows in {**legacy, **core}.items():
        for row in rows:
            id_field = "knowledge_id" if kind == "knowledge" else "media_id" if kind == "media" else None
            rid = str(row.get(id_field) or row.get("destination_id") or row.get("record_ref") or fp(row)) if id_field or row else fp(row)
            key = f"{kind}:{rid}"
            value = fp(row)
            current[key] = value
            if previous.get(key) and previous[key] != value:
                changed += 1
    state = {"version": "1.0", "updated_at": now(), "fingerprints": current,
             "last_run": {"selected": len(selected), "rejected": rejected, "knowledge_changed": knowledge_changed,
                           "core_changed": core_changed, "media_changed": media_changed, "lineage_changed": lineage_changed,
                           "material_changes": changed},
             "policy": "CONTINUOUS_DISCOVERY + AUTO_SELECTION + PROVENANCE + REVIEWABLE_REFERENCE"}
    save(STATE, state)
    save(AUTO_SEED, {"version": "2.0.0", "updated_at": now(), "legacy": legacy, "core": core,
                     "policy": "External evidence remains explicitly attributed; ACTIVE means active reference, not human-certified fact."})
    return state["last_run"]


def main() -> None:
    print(json.dumps(run_once(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
