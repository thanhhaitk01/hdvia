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


def rotation_sample(scope, cycle):
    """One independently auditable topic/facet per province per cycle."""
    if type(cycle) is not int or cycle < 0:
        raise ValueError("Invalid national assessment cycle")
    groups = {}
    for row in scope["rows"]:
        groups.setdefault(row["province_code"], []).append(row)
    expected = {str(p["code"]) for p in PROVINCE_CATALOG_CURRENT["provinces"]}
    if set(groups) != expected or any(len(rows) != 306 for rows in groups.values()):
        raise ValueError("Unbalanced national assessment inventory")
    selected = []
    for offset, code in enumerate(sorted(groups)):
        options = sorted(groups[code], key=lambda row: row["topic_id"])
        if len({r["topic_id"] for r in options}) != 306:
            raise ValueError("Duplicate national assessment facet")
        # Spread the provinces around the complete taxonomy rather than
        # selecting 34 adjacent facets (which can overrepresent one domain).
        # For each province, consecutive cycles still visit all 306 facets
        # exactly once per full rotation. No cumulative coverage is inferred.
        start = offset * len(options) // len(groups)
        row = options[(cycle + start) % len(options)]
        selected.append({**row, "domain": TOPIC_DOMAIN[row["parent_topic_id"]]})
    return selected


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
    # The diagnostic and research inventory must reference the same cells
    # in a given cycle; selection does not grant execution or coverage credit.
    selected = rotation_sample({**scope, "rows": routed}, cycle)
    questions = [{"question_id": r["scope_id"], "entity_id": r["entity_id"],
                  "entity": r["subject"], "entity_type": "PROVINCE",
                  "national_scope_id": r["scope_id"],
                  "domain": r["domain"], "topic_id": r["topic_id"],
                  "required_claim_scopes": [{"entity_id":r["entity_id"], "topic_id":r["topic_id"]}],
                  "question": r["question"], "status": "OPEN",
                  "review_only": True, "execution_authorized": False,
                  "source_read_authorized": False, "publication_authorized": False,
                  "publication_policy": "REVIEW_REQUIRED",
                  "curator_approved_for_publication": False} for r in selected]
    plans = ResearchBrain().plan(questions, max_tasks=len(questions))
    require(len(plans) == len(questions)
            and len({p["task_id"] for p in plans}) == len(questions),
            "Research planner lost or duplicated a scope")
    expected = {q["question_id"]: q for q in questions}
    for plan in plans:
        q = expected[plan["question_id"]]
        require(all(plan.get(k) == q[k] for k in ("entity_id", "topic_id", "domain", "question",
                    "national_scope_id", "required_claim_scopes"))
                and plan["curator_approved_for_publication"] is False,
                "Research plan scope mismatch")
        plan.update(status="WAIT_APPROVED_EXECUTOR", review_only=True, execution_authorized=False,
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


def audit_existing_knowledge(routing, claims, recognize_entity):
    """Exact claim inventory only; never infer completeness or live freshness."""
    from collections import Counter, defaultdict
    from knowledge_claims import latest_claims, has_public_evidence, claim_source_urls
    require(routing["publication_authorized"] is False and routing["executed_research"] == 0,
            "Unexpected routing authority")
    index = defaultdict(list)
    for claim_id, row in latest_claims(claims).items():
        if has_public_evidence(row) and not row.get("related_entity_id"):
            index[(row["entity_id"], row["topic_id"])].append({
                "knowledge_id": claim_id, "source_count": len(claim_source_urls(row))})
    identities = {}
    rows = []
    for row in routing["rows"]:
        eid = row["entity_id"]
        if eid not in identities:
            recognized = recognize_entity(row["subject"])
            entities = recognized.get("entities", [])
            identities[eid] = (len(entities) == 1 and entities[0].get("entity_id") == eid
                               and not recognized.get("ambiguities")
                               and not recognized.get("unresolved_specific")
                               and entities[0].get("recognition_status") != "PENDING_OFFICIAL_RECONCILIATION")
        matches = sorted(index.get((eid, row["topic_id"]), []), key=lambda x: x["knowledge_id"])
        state = ("HOLD_IDENTITY_REVIEW" if not identities[eid] else
                 "REVIEW_EXISTING_EXACT_CLAIMS" if matches else "NEEDS_RESEARCH")
        rows.append({"scope_id": row["scope_id"], "entity_id": eid,
                     "topic_id": row["topic_id"], "state": state,
                     "exact_claims": matches if identities[eid] else [],
                     "coverage_verified": False, "freshness_verified": False,
                     "publication_authorized": False})
    return {"policy": "NATIONAL_EXACT_KNOWLEDGE_AUDIT_ONLY",
            "target_sha": routing["target_sha"], "routing_sha256": digest(json_bytes(routing)),
            "audited_cells": len(rows), "recognized_provinces": sum(identities.values()),
            "province_count": len(identities), "state_counts": dict(Counter(r["state"] for r in rows)),
            "rows": rows, "verified": 0, "published": 0, "score_delta": 0,
            "external_calls": 0, "publication_authorized": False}


def legacy_review_inventory(claims, catalog):
    """Find name/area leads for review, never translate a destination ID to adm."""
    from collections import defaultdict, Counter
    from province_data import _lookup_key
    from knowledge_claims import latest_claims, has_public_evidence
    names = defaultdict(set)
    for p in catalog["provinces"]:
        eid = "adm:" + str(p["code"])
        for name in [p["name"], *p.get("formed_from", []), *p.get("aliases", []),
                     *p.get("tourism_hubs", [])]:
            names[_lookup_key(name)].add(eid)
    output = []
    for cid, row in latest_claims(claims).items():
        if row.get("status") != "VERIFIED" or row.get("valid_to"):
            continue
        candidates = names.get(_lookup_key(row.get("entity")), set())
        if not candidates or row.get("entity_id") in candidates:
            continue
        output.append({"knowledge_id": cid, "original_entity_id": row.get("entity_id"),
                       "original_entity": row.get("entity"), "topic_id": row.get("topic_id"),
                       "domain": row.get("domain"),
                       "candidate_parent_admin_ids": sorted(candidates),
                       "state": "HOLD_AMBIGUOUS_PARENT" if len(candidates) != 1 else
                                "HOLD_DISTINCT_SCOPE_AND_TIME_REVIEW",
                       "existing_public_evidence": bool(has_public_evidence(row)),
                       "identity_equivalence_approved": False, "coverage_credit": False,
                       "freshness_verified": False, "publication_authorized": False})
    return {"policy": "NATIONAL_LEGACY_REFERENCE_REVIEW_ONLY",
            "candidate_count": len(output),
            "state_counts": dict(Counter(r["state"] for r in output)),
            "rows": sorted(output, key=lambda r: r["knowledge_id"]),
            "verified": 0, "published": 0, "score_delta": 0,
            "external_calls": 0, "publication_authorized": False}


def stage_review_batch(routing, audit, root):
    """Exercise isolated task persistence and restart; not a production worker."""
    from memory_brain import MemoryBrain
    from knowledge_claims import requires_curator_review
    require(audit["routing_sha256"] == digest(json_bytes(routing))
            and audit["target_sha"] == routing["target_sha"]
            and audit["publication_authorized"] is False, "Audit binding mismatch")
    rows = {r["scope_id"]: r for r in audit["rows"]}
    require(len(rows) == len(audit["rows"]) == routing["routed_cells"], "Audit inventory mismatch")
    tasks = []
    for plan in routing["plans"]:
        row = rows[plan["question_id"]]
        require(plan["entity_id"] == row["entity_id"] and plan["topic_id"] == row["topic_id"]
                and plan["execution_authorized"] is False
                and plan["source_read_authorized"] is False
                and plan["publication_authorized"] is False
                and requires_curator_review(plan), "Invalid task scope or authorization")
        tasks.append({**plan, "status": row["state"], "review_only": True,
                      "execution_authorized": False, "publication_authorized": False})
    memory = MemoryBrain(root, runtime_root=root)
    require(not memory.data.get("claims") and not memory.data.get("tasks"), "Expected clean sandbox")
    memory.remember_tasks(tasks)
    reopened = MemoryBrain(root, runtime_root=root)
    reopened.remember_tasks(tasks)
    persisted = reopened.refresh()
    require(len(persisted["tasks"]) == len(tasks) and not persisted.get("claims")
            and all(persisted["tasks"][t["task_id"]]["status"] == t["status"]
                    and persisted["tasks"][t["task_id"]]["execution_authorized"] is False
                    and persisted["tasks"][t["task_id"]]["publication_authorized"] is False
                    for t in tasks), "Task replay mismatch")
    return {"policy": "NATIONAL_RESEARCH_MEMORY_SANDBOX_ONLY",
            "target_sha": routing["target_sha"], "audit_sha256": digest(json_bytes(audit)),
            "staged_tasks": len(tasks), "reloaded_tasks": len(persisted["tasks"]),
            "duplicate_tasks": len(persisted["tasks"]) - len(tasks),
            "task_states": [persisted["tasks"][t["task_id"]] for t in tasks],
            "executed_research": 0, "verified": 0, "published": 0,
            "external_calls": 0, "publication_authorized": False}


def load_answer_inventory():
    """Audit the exact isolated file-backed knowledge view used by answers."""
    from unittest.mock import patch
    from knowledge_claims import latest_claims, has_public_evidence, read_packaged_ledger
    from knowledge_layer import TYPED_SEED_FILE, PACKAGED_LEDGER, load_typed_claims
    seed = json.loads(Path(TYPED_SEED_FILE).read_text(encoding="utf-8"))["records"]
    require(isinstance(seed, list) and bool(seed), "Missing reviewed knowledge seed")
    ledger = read_packaged_ledger(Path(PACKAGED_LEDGER))
    combined = tuple(latest_claims([*seed, *ledger]).values())
    with patch.dict(os.environ, {"HDVIA_KNOWLEDGE_LEDGER_BACKEND": "file",
                                "VERCEL_ENV": "production",
                                "HDVIA_BETA3_COGNITION_PREVIEW": "0",
                                "HDVIA_PREVIEW_TYPED_SEED": "0"}):
        public = load_typed_claims()
    expected = {r["knowledge_id"]: r for r in combined if has_public_evidence(r)}
    require({r["knowledge_id"]: r for r in public} == expected,
            "Knowledge audit does not match actual answer loader")
    return public, combined, {"reviewed_seed_records": len(seed),
                              "raw_ledger_records": len(ledger),
                              "answer_visible_claims": len(public),
                              "backend": "ISOLATED_FILE", "preview_seed": False}


def stage_admin_candidates(fixture, catalog, root):
    """Retain dated statutory evidence as held candidates, not current facts."""
    import math
    from research_evidence_ledger import ResearchEvidenceLedger
    require(fixture["policy"] == "DATED_OFFICIAL_ADMIN_EVIDENCE_CANDIDATES_ONLY"
            and fixture["source_url"] == "https://datafiles.chinhphu.vn/cpp/files/vbpq/2025/6/202qh.signed.pdf"
            and fixture["source_effective_date"] == "2025-06-12"
            and fixture["publication_authorized"] is False, "Invalid resolution fixture")
    entities = {"adm:" + str(p["code"]): p for p in catalog["provinces"]}
    rows = fixture["rows"]
    require(len(rows) == len(entities) == 34
            and {r["entity_id"] for r in rows} == set(entities), "Incomplete resolution inventory")
    ledger = ResearchEvidenceLedger(root)
    merged = written = replayed = 0
    tasks = []
    for row in rows:
        p = entities[row["entity_id"]]
        is_merged = len(p["formed_from"]) > 1
        require(row["name_at_2025"] == p["name"]
                and row["predecessors"] == p["formed_from"]
                and row["topic_id"] == "topic:14" and row["as_of"] == "2025-06-12"
                and row["status"] == "CANDIDATE_REVIEW"
                and row["publication_authorized"] is False
                and row["reorganization"] == ("MERGED" if is_merged else "UNCHANGED_UNDER_THIS_RESOLUTION"),
                "Invalid dated administrative scope")
        if is_merged:
            area = row["area_km2_at_resolution"]
            population = row["population_scale_at_resolution"]
            require(type(area) in (int, float) and math.isfinite(area) and area > 0
                    and type(population) is int and population > 0
                    and row["new_government_operating_from"] == "2025-07-01",
                    "Invalid statutory quantities")
            merged += 1
        else:
            require(not any(k in row for k in ("area_km2_at_resolution", "population_scale_at_resolution",
                                               "new_government_operating_from")), "Invented unchanged figures")
        task = {"entity_id": row["entity_id"], "entity": row["name_at_2025"],
                "domain": "ADMIN", "topic_id": row["topic_id"],
                "question": "Nghị quyết 202/2025/QH15 quy định sắp xếp đơn vị này như thế nào vào ngày 12/06/2025?",
                "publication_policy": "REVIEW_REQUIRED", "curator_approved_for_publication": False}
        observation = {"source": "manual_official_resolution_review",
                       "source_url": fixture["source_url"],
                       "accessed_at": fixture["review_date"],
                       "value": {"title": fixture["source_title"],
                                 "description": json.dumps(row, ensure_ascii=False, sort_keys=True),
                                 "reference_only": True}}
        tasks.append((task, observation))
    require(merged == 23, "Wrong statutory merger count")
    for task, observation in tasks:
        written += ledger.record(task, [observation], status="CANDIDATE_REVIEW")["written"]
    reopened = ResearchEvidenceLedger(root)
    for task, observation in tasks:
        replayed += reopened.record(task, [observation], status="CANDIDATE_REVIEW")["skipped_existing"]
    stored = [json.loads(line) for line in reopened.path.read_text(encoding="utf-8").splitlines()]
    require(len(stored) == written == replayed == 34
            and all(r["evidence_status"] == "CANDIDATE_REVIEW"
                    and r["publication_status"] == "NOT_PUBLISHED" for r in stored),
            "Invalid candidate persistence or replay")
    return {"policy": "NATIONAL_DATED_ADMIN_CANDIDATE_SANDBOX_ONLY",
            "fixture_sha256": digest(json_bytes(fixture)),
            "staged_candidates": written, "replay_skipped": replayed,
            "merged": merged, "unchanged": len(rows)-merged,
            "records": stored, "external_calls": 0, "verified": 0,
            "published": 0, "score_delta": 0, "publication_authorized": False}


def local_scope_inventory(catalog, communes, topics, facets, *, target, cycle=0):
    """Compact exhaustive scope: unit x topic/facet, not a million stored tasks.

    Each province contributes one bounded local planning slot per cycle.
    Every unit/topic pair is reachable in deterministic rotation. Catalog
    identity is a candidate, not official row-level reconciliation.
    """
    from collections import Counter, defaultdict
    from research_brain import ResearchBrain
    import re
    require(type(cycle) is int and cycle>=0, "Invalid local cycle")
    provinces={str(p["code"]):p["name"] for p in catalog["provinces"]}
    require(len(provinces)==catalog["count"]==34, "Invalid province catalog")
    units=communes["units"]
    require(len(units)==communes["count"]==3321
            and len({r["code"] for r in units})==3321, "Incomplete commune catalog")
    counts=Counter(r["type"].casefold() for r in units)
    require(counts=={"xã":2599,"phường":709,"đặc khu":13}, "Wrong unit types")
    grouped=defaultdict(list)
    for row in units:
        code=row["code"]; parent=row["province_code"]
        require(isinstance(code,str) and re.fullmatch(r"[0-9]{5}",code)
                and parent in provinces and row["province_name"]==provinces[parent]
                and isinstance(row["name"],str) and bool(row["name"].strip()), "Invalid local identity")
        grouped[parent].append({"entity_id":"adm:"+code,"code":code,
             "name":row["name"],"type":row["type"],"province_code":parent,
             "province_name":provinces[parent],"identity_verified":False})
    require(set(grouped)==set(provinces), "Missing province in commune scope")
    taxonomy_items=sorted([*topics,*facets],key=lambda r:r["id"])
    topic_ids={r["id"] for r in topics}
    require(len(topic_ids)==len(topics)==40 and len(facets)==266
            and len({r["id"] for r in taxonomy_items})==306
            and all(r["parent_topic_id"] in topic_ids for r in facets), "Invalid local taxonomy")
    taxonomy_rows=[{"topic_id":r["id"],"parent_topic_id":r.get("parent_topic_id") or r["id"],
                    "label":r["label"],"domain":TOPIC_DOMAIN[r.get("parent_topic_id") or r["id"]]}
                   for r in taxonomy_items]
    selected=[]; groups=[]
    for i,parent in enumerate(sorted(grouped)):
        rows=sorted(grouped[parent],key=lambda r:r["code"])
        groups.append({"province_code":parent,"province_name":provinces[parent],
                       "unit_count":len(rows),"scope_cells":len(rows)*len(taxonomy_rows),"units":rows})
        # Visit every local unit before rotating to the next topic. Each
        # province completes its own full Cartesian cycle without omissions.
        offset=(cycle+i)%(len(rows)*len(taxonomy_rows))
        unit=rows[offset%len(rows)]; topic=taxonomy_rows[offset//len(rows)]
        key=json.dumps([unit["entity_id"],topic["topic_id"]],ensure_ascii=False,separators=(",",":"))
        sid="national:"+hashlib.sha256(key.encode()).hexdigest()[:24]
        selected.append({"question_id":sid,"national_scope_id":sid,
                         "entity_id":unit["entity_id"],"entity":unit["name"]+", "+unit["province_name"],
                         "domain":topic["domain"],"topic_id":topic["topic_id"],
                         "question":f"Tư liệu đáng tin cậy ghi nhận {topic['label']} tại {unit['name']}, {unit['province_name']} như thế nào?",
                         "review_only":True,"publication_policy":"REVIEW_REQUIRED",
                         "curator_approved_for_publication":False,
                         "execution_authorized":False,"source_read_authorized":False})
    plans=ResearchBrain().plan(selected,max_tasks=34)
    require(len(plans)==34 and len({r["task_id"] for r in plans})==34, "Lost local scope")
    expected={r["question_id"]:r for r in selected}
    for plan in plans:
        q=expected[plan["question_id"]]
        require(all(plan.get(k)==q[k] for k in ("entity_id","topic_id","question","domain")),
                "Local planner scope mismatch")
        plan.update(national_scope_id=q["national_scope_id"],review_only=True,
                    status="WAIT_APPROVED_EXECUTOR",execution_authorized=False,
                    source_read_authorized=False,publication_authorized=False,
                    publication_policy="REVIEW_REQUIRED",curator_approved_for_publication=False)
    return {"policy":"NATIONAL_LOCAL_RESEARCH_SCOPE_INVENTORY_ONLY",
            "target_sha":target,"catalog_sha256":digest(json_bytes(communes)),
            "catalog_data_as_of":communes["data_as_of"],"province_count":34,
            "local_unit_count":len(units),"unit_type_counts":dict(counts),
            "topic_count":40,"facet_count":266,"local_scope_cells":len(units)*306,
            "province_scope_cells":34*306,"combined_scope_cells":(len(units)+34)*306,
            "representation":"CARTESIAN_INVENTORY_NOT_EXECUTED_TASKS",
            "cycle":cycle,"selected_cases":len(plans),"groups":groups,"taxonomy":taxonomy_rows,
            "plans":plans,"applicability":"NOT_ESTABLISHED","identity_verified":False,
            "execution_authorized":False,"source_read_authorized":False,
            "publication_authorized":False,"external_calls":0,"executed_research":0,
            "verified":0,"published":0,"score_delta":0,"formal_acceptance":"LOCKED"}


def stage_local_review_batch(local, root):
    """Use existing memory in an isolated QA sandbox, never the live executor.

    Rebuild exact scope from catalog codes and taxonomy, then verify persistence
    and replay. Scope selection is not evidence of completed research.
    """
    from memory_brain import MemoryBrain
    from knowledge_claims import requires_curator_review
    require(local["policy"]=="NATIONAL_LOCAL_RESEARCH_SCOPE_INVENTORY_ONLY"
            and local["execution_authorized"] is False
            and local["source_read_authorized"] is False
            and local["publication_authorized"] is False
            and local["executed_research"]==0, "Unexpected local scope authority")
    units={u["entity_id"]:u for g in local["groups"] for u in g["units"]}
    topics={t["topic_id"]:t for t in local["taxonomy"]}
    require(len(units)==local["local_unit_count"]==3321 and len(topics)==306,
            "Incomplete local inventory")
    tasks=[]
    parents=set()
    for plan in local["plans"]:
        unit=units.get(plan.get("entity_id"))
        topic=topics.get(plan.get("topic_id"))
        require(unit is not None and topic is not None, "Unknown local scope")
        key=json.dumps([unit["entity_id"],topic["topic_id"]],ensure_ascii=False,separators=(",",":"))
        sid="national:"+hashlib.sha256(key.encode()).hexdigest()[:24]
        expected_question=f"Tư liệu đáng tin cậy ghi nhận {topic['label']} tại {unit['name']}, {unit['province_name']} như thế nào?"
        require(plan["question_id"]==plan["national_scope_id"]==sid
                and plan["entity"]==unit["name"]+", "+unit["province_name"]
                and plan["question"]==expected_question and plan["domain"]==topic["domain"]
                and plan["review_only"] is True and plan["execution_authorized"] is False
                and plan["source_read_authorized"] is False and plan["publication_authorized"] is False
                and requires_curator_review(plan), "Invalid local task scope or authority")
        require(unit["province_code"] not in parents,"Duplicate province selection")
        parents.add(unit["province_code"])
        tasks.append({**plan,"status":"HOLD_LOCAL_IDENTITY_AND_SCOPE_REVIEW"})
    require(len(tasks)==len(parents)==local["province_count"]==34
            and len({t["task_id"] for t in tasks})==34,"Incomplete local selection")
    memory=MemoryBrain(root,runtime_root=root)
    require(memory._shared is None and not memory.data.get("claims")
            and not memory.data.get("tasks"),"Expected clean isolated file sandbox")
    memory.remember_tasks(tasks)
    reopened=MemoryBrain(root,runtime_root=root)
    before=reopened.refresh()["tasks"]
    require(len(before)==34,"Local handoff lost tasks")
    reopened.remember_tasks(tasks)
    after=reopened.refresh()
    require(len(after["tasks"])==34 and not after.get("claims")
            and all({k:v for k,v in after["tasks"][t["task_id"]].items() if k!="updated_at"}
                    =={k:v for k,v in t.items() if k!="updated_at"} for t in tasks),
            "Local replay changed scope or authority")
    return {"policy":"NATIONAL_LOCAL_REVIEW_MEMORY_SANDBOX_ONLY",
            "target_sha":local["target_sha"],"scope_sha256":digest(json_bytes(local)),
            "staged_tasks":len(tasks),"reloaded_tasks":len(after["tasks"]),
            "duplicate_tasks":len(after["tasks"])-len(tasks),"selected_provinces":len(parents),
            "task_states":[after["tasks"][t["task_id"]] for t in tasks],
            "executed_research":0,"external_calls":0,"verified":0,"published":0,
            "publication_authorized":False,"formal_acceptance":"LOCKED"}


def audit_geographic_identity_inventory(local, recognition_index, candidates):
    """Inventory recognized identities and separate unverified POI candidates.

    Administrative core IDs and recognition IDs are different namespaces.
    Matching catalog fields is a diagnostic, not permission to merge them.
    """
    from collections import Counter, defaultdict
    require(local["publication_authorized"] is False and local["executed_research"]==0,
            "Invalid local inventory authority")
    rows_by_id=defaultdict(dict)
    for aliases in recognition_index.values():
        for eid,row in aliases.items():
            require(row.get("entity_id")==eid,"Recognition index identity mismatch")
            key=(row.get("name"),row.get("entity_type"),row.get("province"),
                 row.get("province_code"),row.get("recognition_status"),row.get("is_geographic"))
            rows_by_id[eid][key]=row
    local_links=[]
    for group in local["groups"]:
        for unit in group["units"]:
            rid="adm-commune:"+unit["code"]
            rows=list(rows_by_id.get(rid,{}).values())
            matched=(len(rows)==1 and rows[0].get("name")==unit["name"]
                     and rows[0].get("province_code")==unit["province_code"]
                     and rows[0].get("province")==unit["province_name"]
                     and rows[0].get("entity_type")=="COMMUNE")
            local_links.append({"admin_entity_id":unit["entity_id"],"recognition_entity_id":rid,
                 "province_code":unit["province_code"],
                 "state":"HOLD_OFFICIAL_RECONCILIATION" if matched else "HOLD_RECOGNITION_SCOPE_MISMATCH",
                 "catalog_fields_match":matched,"identity_equivalence_approved":False,
                 "publication_authorized":False})
    require(len(local_links)==local["local_unit_count"],"Incomplete local cross-namespace audit")
    other=[]
    for eid,variants in sorted(rows_by_id.items()):
        rows=list(variants.values())
        if any(r.get("entity_type") in {"PROVINCE","COMMUNE"} for r in rows):
            continue
        row=rows[0]
        other.append({"entity_id":eid,"name":row.get("name"),"entity_type":row.get("entity_type"),
                      "province":row.get("province"),"is_geographic":row.get("is_geographic"),
                      "state":"HOLD_IDENTITY_CONFLICT" if len(rows)!=1 else "HOLD_SCOPE_AND_APPLICABILITY_REVIEW",
                      "identity_verified":False,"publication_authorized":False})
    candidate_rows=[]
    seen=set()
    for row in candidates:
        cid=row.get("candidate_id"); name=row.get("canonical_name_candidate")
        require(isinstance(cid,str) and cid and cid not in seen and isinstance(name,str) and name,
                "Invalid POI candidate inventory")
        seen.add(cid)
        candidate_rows.append({"candidate_id":cid,"name":name,
                               "candidate_status":row.get("candidate_status"),
                               "state":"HOLD_CANDIDATE_SCOPE_REVIEW",
                               "identity_verified":False,"publication_authorized":False})
    return {"policy":"NATIONAL_GEOGRAPHIC_AND_ENTITY_INVENTORY_REVIEW_ONLY",
            "target_sha":local["target_sha"],"local_link_count":len(local_links),
            "local_link_states":dict(Counter(r["state"] for r in local_links)),
            "recognized_non_admin_count":len(other),
            "recognized_type_counts":dict(Counter(r["entity_type"] for r in other)),
            "poi_candidate_count":len(candidate_rows),
            "local_links":local_links,"recognized_non_admin":other,"poi_candidates":candidate_rows,
            "complete_territorial_census":False,"external_calls":0,"executed_research":0,
            "verified":0,"published":0,"publication_authorized":False,"formal_acceptance":"LOCKED"}


def audit_official_poi_source_links(candidates, batches):
    """Bind retained source-name observations, not new geographic facts."""
    from collections import Counter
    from knowledge_claims import public_source_url
    index={}
    for row in candidates:
        for batch in row.get("source_files",[]):
            key=(batch,row.get("normalized_name"))
            index.setdefault(key,[]).append(row)
    output=[]
    for batch,document in sorted(batches.items()):
        seen=set()
        for observation in document["candidates"]:
            name=observation["normalized_name"]
            url=observation["source_url"]
            require(name not in seen and public_source_url(url)
                    and observation["verification_status"]=="UNVERIFIED"
                    and observation["publication_status"]=="NOT_PUBLISHED",
                    "Invalid source observation")
            seen.add(name)
            matches=index.get((batch,name),[])
            exact=[r for r in matches if r.get("canonical_name_candidate")==observation["name"]
                   and url in r.get("source_evidence_refs",[])]
            linked=len(matches)==len(exact)==1
            output.append({"batch":batch,"name":observation["name"],"source_url":url,
                           "candidate_id":exact[0]["candidate_id"] if linked else None,
                           "state":"REVIEW_RETAINED_SOURCE_POINTER" if linked else "HOLD_SOURCE_LINK_MISMATCH",
                           "identity_verified":False,"read_authorized":False,
                           "publication_authorized":False})
    return {"policy":"NATIONAL_POI_SOURCE_LINK_REVIEW_ONLY",
            "observations":len(output),"state_counts":dict(Counter(r["state"] for r in output)),
            "rows":output,"external_calls":0,"verified":0,"published":0,
            "publication_authorized":False}


def audit_retained_name_observations(candidates, batches):
    """Account for every retained observation without creating or merging POIs."""
    from collections import Counter, defaultdict
    from knowledge_claims import public_source_url
    from knowledge_recognition import normalize
    index=defaultdict(list)
    for row in candidates:
        index[normalize(row["canonical_name_candidate"])].append(row)
    seen=set()
    output=[]
    for batch,doc in sorted(batches.items()):
        observations=doc["observations"]
        require(len(observations)==doc["observation_count"],"Observation inventory mismatch")
        for row in observations:
            oid=row["observation_id"]; name=row["name"]; source=row["source_id"]; url=row["source_url"]
            require(isinstance(oid,str) and bool(oid) and oid not in seen
                    and isinstance(name,str) and bool(normalize(name))
                    and isinstance(source,str) and bool(source)
                    and public_source_url(url),"Invalid retained observation")
            seen.add(oid)
            matches=index.get(normalize(name),[])
            linked=[r for r in matches if source in r.get("source_files",[])
                    or url in r.get("source_evidence_refs",[])]
            if len(matches)==1 and len(linked)==1:
                state="REVIEW_EXACT_NAME_AND_SOURCE_POINTER"
            elif len(matches)==1:
                state="HOLD_NAME_MATCH_WITHOUT_SOURCE_BINDING"
            elif matches:
                state="HOLD_AMBIGUOUS_NAME"
            else:
                state="HOLD_NEW_NAME_DISCOVERY"
            output.append({"batch":batch,"observation_id":oid,"name":name,
                           "source_id":source,"source_url":url,
                           "candidate_ids":sorted(r["candidate_id"] for r in matches),
                           "source_pointer_candidate_ids":sorted(r["candidate_id"] for r in linked),
                           "state":state,"identity_verified":False,
                           "read_authorized":False,"publication_authorized":False})
    return {"policy":"NATIONAL_RETAINED_NAME_OBSERVATION_REVIEW_ONLY",
            "observations":len(output),"batch_count":len(batches),
            "state_counts":dict(Counter(r["state"] for r in output)),
            "unique_observed_names":len({normalize(r["name"]) for r in output}),
            "rows":output,"external_calls":0,"verified":0,"published":0,
            "new_canonical_entities":0,"publication_authorized":False}


def validate_unlinked_observation_queue(review, queue):
    """Check every retained discovery observation; no new canonical ID is assigned."""
    require(queue["policy"]=="RETAINED_UNLINKED_NAME_REVIEW_ONLY"
            and queue["source_read_authorized"] is False
            and queue["publication_authorized"] is False, "Unsafe intake queue")
    expected={r["observation_id"]:r for r in review["rows"] if r["state"]=="HOLD_NEW_NAME_DISCOVERY"}
    require(len(queue["rows"])==queue["count"]==len(expected)
            and len({r["observation_id"] for r in queue["rows"]})==len(expected),
            "Unlinked intake coverage mismatch")
    for row in queue["rows"]:
        prior=expected.get(row["observation_id"])
        require(prior is not None and all(row[k]==prior[k] for k in ("name","source_id","source_url","state"))
                and row["source_batch"]==f"data/warehouse/poi_name_source_observations_{prior['batch']}.json"
                and row["identity_verified"] is False and row["source_read_authorized"] is False
                and row["publication_authorized"] is False and "entity_id" not in row,
                "Unlinked intake scope or authority mismatch")
    return {"policy":"RETAINED_UNLINKED_NAME_REVIEW_VALIDATED","observations":len(expected),
            "new_canonical_entities":0,"external_calls":0,"verified":0,"published":0,
            "publication_authorized":False}


def stage_name_source_review(review, root):
    """Persist source-link review tasks without assuming same-name identity."""
    from collections import Counter
    from memory_brain import MemoryBrain
    from research_brain import task_identity
    from knowledge_claims import public_source_url
    require(review["policy"]=="NATIONAL_RETAINED_NAME_OBSERVATION_REVIEW_ONLY"
            and review["publication_authorized"] is False
            and review["verified"]==0, "Invalid name review authority")
    tasks=[]
    seen=set()
    for row in review["rows"]:
        if row["state"]!="HOLD_NAME_MATCH_WITHOUT_SOURCE_BINDING":
            continue
        require(len(row["candidate_ids"])==1 and not row["source_pointer_candidate_ids"]
                and row["identity_verified"] is False and row["read_authorized"] is False
                and row["publication_authorized"] is False
                and public_source_url(row["source_url"]), "Unsafe source review observation")
        oid=row["observation_id"]
        require(oid not in seen,"Duplicate source review observation")
        seen.add(oid)
        candidate=row["candidate_ids"][0]
        scope=json.dumps([candidate,oid,row["source_id"],row["source_url"],row["name"]],
                         ensure_ascii=False,separators=(",",":"))
        qid="poi-source-review:"+hashlib.sha256(scope.encode()).hexdigest()[:24]
        task={"question_id":qid,"candidate_id":candidate,
              "entity":row["name"],"domain":"GEOGRAPHY",
              "question":f"Tên địa điểm {row['name']} trong hồ sơ nguồn {oid} có thực sự cùng đối tượng với ứng viên {candidate} không?",
              "observation_id":oid,"source_id":row["source_id"],"source_url":row["source_url"],
              "status":"HOLD_SOURCE_IDENTITY_REVIEW","review_only":True,
              "execution_authorized":False,"source_read_authorized":False,
              "publication_authorized":False,"identity_verified":False,
              "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False}
        task["task_id"]=task_identity(task)
        tasks.append(task)
    require(len(tasks)==review["state_counts"].get("HOLD_NAME_MATCH_WITHOUT_SOURCE_BINDING",0)
            and len({t["task_id"] for t in tasks})==len(tasks), "Source review coverage mismatch")
    memory=MemoryBrain(root,runtime_root=root)
    require(memory._shared is None and not memory.data.get("claims")
            and not memory.data.get("tasks"), "Expected clean isolated file sandbox")
    memory.remember_tasks(tasks)
    reopened=MemoryBrain(root,runtime_root=root)
    require(len(reopened.refresh()["tasks"])==len(tasks),"Source review handoff lost tasks")
    reopened.remember_tasks(tasks)
    after=reopened.refresh()
    require(len(after["tasks"])==len(tasks) and not after.get("claims")
            and all({k:v for k,v in after["tasks"][t["task_id"]].items() if k!="updated_at"}
                    ==t for t in tasks), "Source review replay changed scope or authority")
    return {"policy":"NATIONAL_SOURCE_LINK_REVIEW_MEMORY_SANDBOX_ONLY",
            "staged_tasks":len(tasks),"reloaded_tasks":len(after["tasks"]),
            "distinct_candidate_ids":len({t["candidate_id"] for t in tasks}),
            "distinct_source_ids":len({t["source_id"] for t in tasks}),
            "duplicate_tasks":len(after["tasks"])-len(tasks),
            "task_states":[after["tasks"][t["task_id"]] for t in tasks],
            "executed_research":0,"external_calls":0,"verified":0,"published":0,
            "publication_authorized":False}


def main():
    with offline():
        result = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(),
                             target=os.environ["SELFQA_TARGET_SHA"])
        routing = route_scope(result, cycle=int(os.environ.get("GITHUB_RUN_NUMBER", "0")))
        communes=json.loads(Path("data/warehouse/commune_catalog_2026.json").read_text(encoding="utf-8"))
        local=local_scope_inventory(PROVINCE_CATALOG_CURRENT,communes,taxonomy(),deep_facets(),
                                    target=result["target_sha"],cycle=routing["cycle"])
        from tempfile import TemporaryDirectory
        from knowledge_recognition import recognize
        from province_data import load_provinces_2025
        public, combined, inventory = load_answer_inventory()
        audit = audit_existing_knowledge(routing, public, recognize)
        audit["answer_inventory"] = inventory
        audit["legacy_review"] = legacy_review_inventory(combined, PROVINCE_CATALOG_CURRENT)
        fixture = json.loads(Path("qa/fixtures/national_admin_resolution_2025_candidates.json").read_text(encoding="utf-8"))
        with TemporaryDirectory(prefix="hdvia-admin-candidates-") as tmp:
            admin = stage_admin_candidates(fixture, load_provinces_2025(), Path(tmp))
        audit["dated_admin_candidate_count"] = admin["staged_candidates"]
        with TemporaryDirectory(prefix="hdvia-national-review-") as tmp:
            staged = stage_review_batch(routing, audit, Path(tmp))
        with TemporaryDirectory(prefix="hdvia-local-review-") as tmp:
            local_memory=stage_local_review_batch(local,Path(tmp))
        local["review_memory"]=local_memory
        from knowledge_recognition import build_index
        recognition,_=build_index()
        poi=json.loads(Path("data/warehouse/poi_name_candidates_v1.json").read_text(encoding="utf-8"))
        entity_audit=audit_geographic_identity_inventory(local,recognition[False],poi["candidates"])
        local["entity_inventory_review"]=entity_audit
        batches={f"official_source_batch_{i:03d}":json.loads(Path(
            f"data/warehouse/poi_name_candidates_official_sources_batch_{i:03d}.json").read_text(encoding="utf-8"))
            for i in (1,2)}
        poi_sources=audit_official_poi_source_links(poi["candidates"],batches)
        local["poi_source_link_review"]=poi_sources
        observations={f"batch_{i:03d}":json.loads(Path(
            f"data/warehouse/poi_name_source_observations_batch_{i:03d}.json").read_text(encoding="utf-8"))
            for i in range(3,11)}
        name_review=audit_retained_name_observations(poi["candidates"],observations)
        local["retained_name_review"]=name_review
        unlinked_queue=json.loads(Path("data/warehouse/poi_unlinked_observation_review_v1.json").read_text(encoding="utf-8"))
        local["unlinked_queue_review"]=validate_unlinked_observation_queue(name_review,unlinked_queue)
        with TemporaryDirectory(prefix="hdvia-source-link-review-") as tmp:
            source_review=stage_name_source_review(name_review,Path(tmp))
        local["source_link_review_memory"]=source_review
    path = Path("qa-results/national-research-scope.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json_bytes(result))
    (path.parent / "national-local-research-scope.json").write_bytes(json_bytes(local))
    print("HDVIA_NATIONAL_LOCAL_RESEARCH_SCOPE "+json.dumps(
        {k:v for k,v in local.items() if k not in {"groups","taxonomy","plans","review_memory","entity_inventory_review","poi_source_link_review","retained_name_review","unlinked_queue_review","source_link_review_memory"}},ensure_ascii=False))
    print("HDVIA_NATIONAL_LOCAL_REVIEW_MEMORY "+json.dumps(
        {k:v for k,v in local_memory.items() if k!="task_states"},ensure_ascii=False))
    print("HDVIA_NATIONAL_ENTITY_INVENTORY "+json.dumps(
        {k:v for k,v in entity_audit.items() if k not in {"local_links","recognized_non_admin","poi_candidates"}},ensure_ascii=False))
    print("HDVIA_NATIONAL_POI_SOURCE_LINKS "+json.dumps(
        {k:v for k,v in poi_sources.items() if k!="rows"},ensure_ascii=False))
    print("HDVIA_NATIONAL_RETAINED_NAMES "+json.dumps(
        {k:v for k,v in name_review.items() if k!="rows"},ensure_ascii=False))
    print("HDVIA_NATIONAL_UNLINKED_INTAKE "+json.dumps(local["unlinked_queue_review"],ensure_ascii=False))
    print("HDVIA_NATIONAL_SOURCE_LINK_REVIEW_MEMORY "+json.dumps(
        {k:v for k,v in source_review.items() if k!="task_states"},ensure_ascii=False))
    (path.parent / "national-research-routing.json").write_bytes(json_bytes(routing))
    (path.parent / "national-knowledge-audit.json").write_bytes(json_bytes(audit))
    (path.parent / "national-research-memory.json").write_bytes(json_bytes(staged))
    (path.parent / "national-admin-candidates.json").write_bytes(json_bytes(admin))
    print("HDVIA_NATIONAL_ADMIN_CANDIDATES " + json.dumps(
        {k:v for k,v in admin.items() if k != "records"}, ensure_ascii=False))
    print("HDVIA_NATIONAL_KNOWLEDGE_AUDIT " + json.dumps(
        {k:v for k,v in audit.items() if k not in {"rows", "legacy_review"}}, ensure_ascii=False))
    print("HDVIA_NATIONAL_LEGACY_REVIEW " + json.dumps(
        {k:v for k,v in audit["legacy_review"].items() if k != "rows"}, ensure_ascii=False))
    print("HDVIA_NATIONAL_RESEARCH_MEMORY " + json.dumps(
        {k:v for k,v in staged.items() if k != "task_states"}, ensure_ascii=False))
    print("HDVIA_NATIONAL_RESEARCH_ROUTING " + json.dumps(
        {k:v for k,v in routing.items() if k not in {"rows", "plans", "source_routes"}}, ensure_ascii=False))
    print("HDVIA_NATIONAL_RESEARCH_SCOPE " + json.dumps(
        {k:v for k,v in result.items() if k != "rows"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
