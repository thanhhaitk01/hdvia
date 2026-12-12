"""Offline national research inventory, not executed research or acceptance.

Administrative scope comes from the dated catalog. A topic cell is a question
to investigate, never evidence that a feature or fact exists in a province.
"""
import hashlib
import json
import os
from pathlib import Path

from province_data import PROVINCE_CATALOG_CURRENT
from knowledge_recognition import taxonomy, deep_facets
from selfqa_research_queue import require, json_bytes, digest
from selfqa_feedback_loop import offline


def build_scope(catalog, topics, facets, *, target):
    provinces = sorted(catalog["provinces"], key=lambda p: str(p["code"]))
    require(catalog["count"] == len(provinces) == 34
            and len({str(p["code"]) for p in provinces}) == 34
            and len({p["name"] for p in provinces}) == 34, "Invalid provincial inventory")
    topic_ids = {t["id"] for t in topics}
    facet_ids = {f["id"] for f in facets}
    require(len(topics) == len(topic_ids) == 40 and len(facets) == len(facet_ids) == 266
            and not topic_ids.intersection(facet_ids)
            and all(f["parent_topic_id"] in topic_ids for f in facets), "Invalid topic inventory")
    rows = []
    # Interleave provinces inside each topic to avoid concentrating the initial
    # inventory on the largest tourism destinations.
    for item in sorted([*topics, *facets], key=lambda t: (bool(t.get("parent_topic_id")), t["id"])):
        topic = item["id"]
        parent = item.get("parent_topic_id") or topic
        for province in provinces:
            entity = "adm:" + str(province["code"])
            name = province["name"]
            key = json.dumps([entity, topic], ensure_ascii=False, separators=(",", ":"))
            rows.append({
                "scope_id": "national:" + hashlib.sha256(key.encode()).hexdigest()[:24],
                "entity_id": entity, "province_code": str(province["code"]),
                "subject": name, "topic_id": topic, "parent_topic_id": parent,
                "label": item["label"], "source_hints": item.get("source_ids", []),
                "question": f"Tư liệu đáng tin cậy ghi nhận nội dung {item['label']} gắn với {name} như thế nào?",
                "state": "PENDING_RESEARCH_SCOPE_REVIEW",
                "applicability": "NOT_ESTABLISHED", "identity_verified": False,
                "source_read_authorized": False, "publication_authorized": False,
            })
    require(len({r["scope_id"] for r in rows}) == len(rows), "Duplicate research scope")
    return {"policy": "NATIONAL_RESEARCH_SCOPE_INVENTORY_ONLY",
            "target_sha": target, "catalog_version": catalog["version"],
            "catalog_sha256": digest(json_bytes(catalog)),
            "taxonomy_sha256": digest(json_bytes({"topics": list(topics), "facets": list(facets)})),
            "province_count": len(provinces), "topic_count": len(topics), "facet_count": len(facets),
            "scope_cells": len(rows), "parent_topic_cells": len(provinces)*len(topics),
            "facet_cells": len(provinces)*len(facets),
            "rows": rows, "executed_research": 0, "external_calls": 0,
            "verified": 0, "published": 0, "score_delta": 0,
            "publication_authorized": False, "formal_acceptance": "LOCKED"}


def main():
    with offline():
        result = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(),
                             target=os.environ["SELFQA_TARGET_SHA"])
    path = Path("qa-results/national-research-scope.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json_bytes(result))
    print("HDVIA_NATIONAL_RESEARCH_SCOPE " + json.dumps(
        {k:v for k,v in result.items() if k != "rows"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
