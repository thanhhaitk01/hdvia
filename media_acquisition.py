"""HDVIA media acquisition runner for the 6-layer data fusion pipeline.

It collects candidate image metadata from open/licensed APIs, scores them with
VerifiedImageResolver, and retains publication-ready or identity-held metadata.
The live application can still fail closed when a verified image is unavailable.
"""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from datetime import datetime, timezone
from typing import Any, Dict, List

from api_adapters import OpenAPIAdapter
from entity_resolution import EntityResolver
from image_entity_resolution import VerifiedImageResolver
from media_warehouse import (
    EXACT_IMAGE_SUBJECT_BINDING, build_media_record, observed_image_subject_matches,
    pixel_verification_passes, upsert_records,
)
from official_source_discovery import discover_official_sources

DEFAULT_TARGETS = [
    "Chùa Cầu Hội An", "Phố cổ Hội An", "Mỹ Sơn", "Bà Nà Hills", "Sơn Trà",
    "Đà Nẵng", "Huế", "Hà Nội", "Hạ Long", "Phong Nha"
]


def canonical_media_subject(name, provider_entity, result):
    """Bind the image subject, not an equivalence of administrative entities.

    Exact local identity, provider label/ID and an explicit observed subject
    must agree. A search confidence score or filename alone is insufficient.
    Unresolved or broad administrative targets remain review work.
    """
    import re
    from knowledge_recognition import recognize, normalize
    if not isinstance(provider_entity,dict) or not isinstance(result,dict):
        return None
    resolved=recognize(name)
    entities=resolved.get("entities",[])
    if (len(entities)!=1 or resolved.get("ambiguities") or resolved.get("unresolved_specific")
            or not entities[0].get("is_geographic")
            or entities[0].get("recognition_status") not in {"CATALOG","NAME_REFERENCE"}
            or entities[0].get("entity_type") in {"PROVINCE","COMMUNE"}
            or normalize(entities[0].get("name"))!=normalize(name)):
        return None
    subject=entities[0]
    if not subject.get("entity_id"):
        return None
    wd=provider_entity.get("wikidata")
    if not isinstance(wd,dict):
        return None
    external_id=wd.get("id")
    if (not isinstance(external_id,str) or not re.fullmatch(r"Q[1-9][0-9]*",external_id)
            or result.get("entity_id")!=external_id
            or provider_entity.get("confidence")!="HIGH"
            or normalize(wd.get("label"))!=normalize(subject["name"])
            or not pixel_verification_passes(result)):
        return None
    visual=result.get("visual_verification") or {}
    if not observed_image_subject_matches(visual, [subject["name"]]):
        return None
    return {"entity_id":subject["entity_id"],"entity_name":subject["name"],
            "provider_entity_id":external_id,"binding_method":EXACT_IMAGE_SUBJECT_BINDING,
            "provider_label":wd["label"],"subject_scope":"IMAGE_SUBJECT_ONLY"}


def run(targets: List[str]) -> Dict[str, Any]:
    adapter = OpenAPIAdapter()
    entity_resolver = EntityResolver(adapter)
    image_resolver = VerifiedImageResolver(adapter)
    records = []
    stats = {"targets": len(targets), "verified": 0, "rejected": 0, "identity_review": 0, "errors": []}
    from research_task_admission import research_stopped
    candidate_mode = os.getenv("HDVIA_LEARNING_CANDIDATE_ONLY") == "1"
    for name in targets:
        if candidate_mode and research_stopped():
            return {**stats, "state": "HOLD_AUTOMATION_STOPPED"}
        try:
            entity = entity_resolver.resolve(name)
            lat = lon = None
            geo = adapter.geocode(name)
            rows = ((geo.get("data") or {}).get("results") or []) if geo.get("ok") else []
            if rows:
                lat, lon = rows[0].get("latitude"), rows[0].get("longitude")
            result = image_resolver.resolve(name, entity=entity, lat=lat, lon=lon)
            if not result.get("ok") and entity.get("confidence") in {"HIGH", "MEDIUM"}:
                # Official/local tourism discovery is optional and review-safe.
                # Discovered pages are candidates; they are never auto-published
                # merely because the page returned an image.
                official = discover_official_sources(name, limit=3)
                for src in official:
                    if src.get("image_url"):
                        candidate = {
                            "url": src["image_url"], "title": src.get("title"),
                            "description": src.get("snippet", ""), "_source": "official_source",
                            "source_url": src.get("url"),
                        }
                        score, evidence = image_resolver._candidate_score(
                            candidate, name, image_resolver._aliases(name, entity), lat, lon,
                            image_resolver._wikidata_id(entity), direct_entity=False, geo_source=False)
                        if score >= image_resolver.ACCEPT_CONFIDENCE:
                            result = {
                                "ok": True, "name": name, "image_url": candidate["url"],
                                "confidence": "HIGH", "score": round(score, 1),
                                "title": candidate.get("title"), "source": "official_source",
                                "source_url": candidate.get("source_url"),
                                "entity_id": image_resolver._wikidata_id(entity),
                                "evidence": evidence, "resolver_version": image_resolver.VERSION,
                                "provenance": {"source": "official_source", "license": "REVIEW_REQUIRED"},
                            }
                            break
            if result.get("ok") and pixel_verification_passes(result):
                binding=canonical_media_subject(name,entity,result)
                provider_id=str(result.get("entity_id") or "")
                record = build_media_record(
                    entity_id=binding["entity_id"] if binding else provider_id,
                    entity_name=binding["entity_name"] if binding else name,
                    provider_entity_id=provider_id,
                    identity_binding=binding,
                    candidate={
                        "url": result.get("image_url"), "title": result.get("title"),
                        "artist": result.get("artist"),
                        "license": (result.get("provenance") or {}).get("license"),
                        "_source": result.get("source"), "source_url": result.get("source_url"),
                    }, score=result.get("score", 0), confidence=result.get("confidence", "LOW"),
                    evidence={**(result.get("evidence") or {}), "visual_verification": result.get("visual_verification") or {}},
                )
                if record.get("verified"):
                    if binding:
                        records.append(record); stats["verified"] += 1
                    else:
                        # Retain the source and pixel evidence without promoting
                        # an external-ID record into an unrelated local identity.
                        record.update(verified=False,status="CANDIDATE",
                                      identity_binding={"state":"HOLD_CANONICAL_IMAGE_SUBJECT_REVIEW"})
                        records.append(record); stats["identity_review"] += 1
                else:
                    stats["rejected"] += 1
            else:
                stats["rejected"] += 1
        except Exception as exc:
            stats["errors"].append({"target": name, "error": str(exc)[:300]})
    if records and not (candidate_mode and research_stopped()):
        stats["warehouse"] = upsert_records(records)
    return stats


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", action="append", dest="targets")
    parser.add_argument("--photo-plan", action="store_true", help="Read-only nationwide metadata plan")
    parser.add_argument("--compare-photo", nargs=2, metavar=("ENTITY_ID", "FILE"), help="Local geometric review")
    args = parser.parse_args()
    from research_task_admission import research_stopped
    import national_photo_discovery as discovery
    if args.photo_plan:
        rows = discovery.inventory()
        report = {"targets": len(rows), "units": len({r["admin_code"] for r in rows}),
                  "priorities": dict(Counter(r["priority"] for r in rows)),
                  "plan": discovery.plan(), "network_calls": 0, "publication_authorized": False}
    elif args.compare_photo:
        report = discovery.review_file(*args.compare_photo)
    elif research_stopped():
        report = {"state": "HOLD_AUTOMATION_STOPPED", "publication_authorized": False}
    elif os.getenv("HDVIA_LEARNING_CANDIDATE_ONLY") == "1" and not args.targets:
        if not discovery._allowed():
            report = {"state": "HOLD_AUTOMATION", "publication_authorized": False}
        else:
            # Share the ten existing target slots. Rotate the five retained
            # legacy targets each day. The new half never fetches any JPEG.
            offset = datetime.now(timezone.utc).date().toordinal() % 2
            new = discovery.discover(Path(__file__).resolve().parent)
            attempted = new["state"] in {"METADATA_REVIEW", "PARTIAL_SEARCH", "HOLD_NO_SEARCH_RESULTS"}
            report = run(DEFAULT_TARGETS[offset::2]) if attempted and discovery._allowed() else {}
            report["photo_discovery"] = new
    else:
        report = run(args.targets or DEFAULT_TARGETS)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
