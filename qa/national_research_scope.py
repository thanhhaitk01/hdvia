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


# Explicit, auditable routing for every parent topic. This does not assert
# that all facets are applicable, or that any reference is approved.
TOPIC_DOMAIN = dict(zip(
    [f"topic:{i:02d}" for i in range(1, 41)],
    ("GEOGRAPHY", "GEOGRAPHY", "WEATHER", "GEOGRAPHY", "NATURE", "NATURE",
     "NATURE", "NATURE", "HISTORY", "HISTORY", "HISTORY", "HISTORY", "HISTORY",
     "ADMIN", "HISTORY", "HISTORY", "PEOPLE", "CULTURE", "FESTIVAL",
     "RELIGION", "RELIGION", "CULTURE", "CULTURE", "CULTURE", "CULTURE",
     "FOOD", "ARCHITECTURE", "ECONOMY", "ECONOMY", "ECONOMY", "PEOPLE",
     "CURRENT", "ROUTE", "ADMIN", "ECONOMY", "TOURISM", "TOURISM", "TOURISM",
     "SERVICE", "TOURISM")
))


def route_scope(scope, *, cycle=0):
    """Plan all cells cheaply; exercise a bounded, balanced ResearchBrain batch."""
    from collections import Counter
    from source_registry import source_keys_for, free_reference_access
    from research_brain import ResearchBrain
    from knowledge_lifecycle_policy import classify

    require(scope["policy"] == "NATIONAL_RESEARCH_SCOPE_INVENTORY_ONLY"
            and scope["publication_authorized"] is False
            and scope["executed_research"] == 0, "Unexpected scope authority")
    rows = scope["rows"]
    require(len(rows) == scope["scope_cells"]
            and len({r["scope_id"] for r in rows}) == len(rows), "Invalid scope rows")
    require({r["parent_topic_id"] for r in rows} == set(TOPIC_DOMAIN),
            "Unmapped parent topic")
    registry = {}
    for domain in sorted(set(TOPIC_DOMAIN.values())):
        sources = source_keys_for(domain)
        registry[domain] = {"source_candidates": sources,
                            "free_reference_candidates": [s for s in sources
                                if free_reference_access(s) == "FREE_REFERENCE_CANDIDATE"]}
    routed = []
    grouped = {}
    for row in rows:
        require(row["source_read_authorized"] is False and row["publication_authorized"] is False
                and row["applicability"] == "NOT_ESTABLISHED", "Unexpected scope approval")
        domain = TOPIC_DOMAIN[row["parent_topic_id"]]
        entry = {**row, "domain": domain,
                 "lifecycle": classify(domain, row["question"]),
                 "source_route_key": domain,
                 "state": "WAIT_APPROVED_EXECUTOR" if registry[domain]["source_candidates"]
                          else "HOLD_SOURCE_DISCOVERY",
                 "execution_authorized": False}
        routed.append(entry)
        grouped.setdefault(row["province_code"], []).append(entry)
    require(len(grouped) == scope["province_count"]
            and all(len(v) == scope["topic_count"] + scope["facet_count"]
                    for v in grouped.values()), "Unbalanced research scope")
    # One slot per province; rotate topic choices without claiming durable
    # progress. A separate checkpoint is required before actual execution.
    selected = []
    for i, code in enumerate(sorted(grouped)):
        options = sorted(grouped[code], key=lambda r: r["topic_id"])
        selected.append(options[(int(cycle) + i) % len(options)])
    questions = [{"question_id": r["scope_id"], "entity_id": r["entity_id"],
                  "entity": r["subject"], "entity_type": "PROVINCE",
                  "domain": r["domain"], "topic_id": r["topic_id"],
                  "question": r["question"], "status": "OPEN",
                  "publication_policy": "REVIEW_REQUIRED",
                  "curator_approved_for_publication": False} for r in selected]
    plans = ResearchBrain().plan(questions, max_tasks=len(questions))
    require(len(plans) == len(questions)
            and len({p["task_id"] for p in plans}) == len(questions),
            "Research planner lost or duplicated a scope")
    expected = {q["question_id"]: q for q in questions}
    for plan in plans:
        q = expected[plan["question_id"]]
        require(all(plan.get(k) == q[k] for k in ("entity_id", "topic_id", "domain", "question"))
                and plan["curator_approved_for_publication"] is False,
                "Research plan scope mismatch")
        plan.update(status="WAIT_APPROVED_EXECUTOR", execution_authorized=False,
                    source_read_authorized=False, publication_authorized=False)
    return {"policy": "NATIONAL_RESEARCH_ROUTING_REVIEW_ONLY",
            "target_sha": scope["target_sha"], "scope_sha256": digest(json_bytes(scope)),
            "cycle": int(cycle), "routed_cells": len(routed),
            "province_count": len(grouped), "domain_counts": dict(Counter(r["domain"] for r in routed)),
            "state_counts": dict(Counter(r["state"] for r in routed)),
            "source_routes": registry, "selected_cases": len(plans),
            "selected_provinces": len({p["entity_id"] for p in plans}),
            "rows": routed, "plans": plans, "executed_research": 0, "external_calls": 0,
            "verified": 0, "published": 0, "score_delta": 0,
            "publication_authorized": False, "formal_acceptance": "LOCKED"}


def main():
    with offline():
        result = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(),
                             target=os.environ["SELFQA_TARGET_SHA"])
        routing = route_scope(result, cycle=int(os.environ.get("GITHUB_RUN_NUMBER", "0")))
    path = Path("qa-results/national-research-scope.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json_bytes(result))
    (path.parent / "national-research-routing.json").write_bytes(json_bytes(routing))
    print("HDVIA_NATIONAL_RESEARCH_ROUTING " + json.dumps(
        {k:v for k,v in routing.items() if k not in {"rows", "plans", "source_routes"}}, ensure_ascii=False))
    print("HDVIA_NATIONAL_RESEARCH_SCOPE " + json.dumps(
        {k:v for k,v in result.items() if k != "rows"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
