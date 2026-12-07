"""HDVIA BETA 2.1/2.4 scheduled autonomous learning loop."""
from __future__ import annotations
import json
from pathlib import Path
import re
import unicodedata
from intelligence_orchestrator import IntelligenceOrchestrator
from entity_capability_engine import EntityCapabilityEngine
import poi_review_queue
BASE=Path(__file__).resolve().parent


def _normalise_place_name(value):
    """Normalise formatting only; retain Vietnamese diacritics to avoid false matches."""
    value = unicodedata.normalize("NFKC", str(value or "")).casefold().strip()
    value = value.replace("–", "-").replace("—", "-")
    value = re.sub(r"\s+", " ", value)
    value = re.sub(r"\s*-\s*", "-", value)
    return value


def _valid_coordinates(lat, lon):
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    return -90 <= lat <= 90 and -180 <= lon <= 180


def _coordinate_index():
    data = load(BASE / "data" / "warehouse" / "coordinate_index.json", {})
    records = data.get("records", {}) if isinstance(data, dict) else {}
    if not isinstance(records, dict):
        return {}
    index = {}
    for key, record in records.items():
        if not isinstance(record, dict):
            continue
        lat, lon = record.get("lat"), record.get("lon")
        # Only attach coordinates cross-checked by both canonical providers.
        # Single-source MEDIUM entries remain candidates for live resolution.
        if str(record.get("confidence") or "").upper() != "HIGH":
            continue
        if not _valid_coordinates(lat, lon):
            continue
        # Only canonical key/name/source_query; provider labels can be misleading.
        for name in {key, record.get("name"), record.get("source_query")}:
            normalised = _normalise_place_name(name)
            if normalised:
                index.setdefault(normalised, []).append(record)
    return index


def _attach_index_coordinates(entity, index):
    """Attach coordinates only on a unique canonical-name match."""
    lat_present = entity.get("lat") is not None
    lon_present = entity.get("lon") is not None
    if _valid_coordinates(entity.get("lat"), entity.get("lon")):
        return entity
    if lat_present or lon_present:
        # A partial or invalid embedded pair must not be silently replaced by
        # a different place's coordinates. Let the downstream resolver handle it.
        entity["coordinate_resolution_required"] = True
        entity.pop("lat", None)
        entity.pop("lon", None)
        return entity
    matches = index.get(_normalise_place_name(entity.get("name")), [])
    unique = {(float(r["lat"]), float(r["lon"])): r for r in matches}
    if len(unique) != 1:
        return entity
    record = next(iter(unique.values()))
    entity["lat"], entity["lon"] = next(iter(unique))
    entity["coordinate_source"] = record.get("source", "coordinate_index")
    entity["coordinate_confidence"] = record.get("confidence")
    entity["coordinate_updated_at"] = record.get("updated_at")
    return entity

def load(p, default):
    try:
        return json.loads(p.read_text(encoding="utf8"))
    except Exception:
        return default

def research_policy():
    path = BASE / "data" / "acquisition" / "autonomous_research_policy_v1.json"
    policy = load(path, {})
    return policy if isinstance(policy, dict) else {}

def discover_entities():
    candidates=[]
    roots=[BASE/"data"/"warehouse",BASE/"data"/"acquisition"]
    preferred={"entity_registry.json","seed_v2.json","auto_seed.json","smart_knowledge_cache.json","candidates.json","continuous_learning_candidates.json"}
    files=[]
    for root in roots:
        if root.exists():
            files.extend([p for p in root.rglob("*.json") if p.name in preferred or "entity" in p.name.lower() or "seed" in p.name.lower()])
    coordinate_index = _coordinate_index()
    candidate_path = BASE / "data" / "warehouse" / "poi_name_candidates_v1.json"
    candidate_data = load(candidate_path, {})
    candidate_rows = candidate_data.get("candidates", []) if isinstance(candidate_data, dict) else []
    for row in candidate_rows if isinstance(candidate_rows, list) else []:
        if not isinstance(row, dict):
            continue
        candidate_id = str(row.get("candidate_id") or "").strip()
        name = str(row.get("canonical_name_candidate") or "").strip()
        if not candidate_id or not name:
            continue
        status = str(row.get("candidate_status") or "").upper()
        identity_status = str(row.get("identity_resolution_status") or "UNRESOLVED").upper()
        type_status = str(row.get("type_assignment_status") or "").upper()
        if status.startswith("HOLD_") or identity_status.startswith("HOLD_") or type_status.startswith("HOLD_"):
            continue
        place_type = str(row.get("primary_place_type_id") or "")
        if place_type.startswith("place_type:rel:"):
            entity_type = "RELIGIOUS_SITE"
        elif place_type.startswith("place_type:his:") or place_type.startswith("place_type:her:"):
            entity_type = "HISTORICAL_SITE"
        else:
            entity_type = None
        candidates.append({
            "entity_id": candidate_id, "candidate_id": candidate_id, "name": name,
            "entity_type": entity_type, "candidate_status": status or "PENDING_ENTITY_RESOLUTION",
            "identity_resolution_status": identity_status,
            "source_catalog_category": row.get("source_catalog_category"),
            "primary_place_type_id": place_type or None,
            "research_domains": research_policy().get("research_domains", ["GEOGRAPHY", "HISTORY", "CULTURE", "FESTIVAL", "FOOD"]),
            "publication_status": row.get("publication_status", "NOT_PUBLISHED"),
            "curator_approved_for_publication": row.get("curator_approved_for_publication") is True,
        })
    for p in files:
        d=load(p,{})
        rows=[]
        if isinstance(d,dict):
            for key in ("entities","records","items"):
                if isinstance(d.get(key),list): rows.extend(d[key])
            if isinstance(d.get("profiles"),dict): rows.extend(d["profiles"].values())
        elif isinstance(d,list):
            rows=d
        for r in rows:
            if not isinstance(r,dict): continue
            name=r.get("name") or r.get("place") or r.get("target") or r.get("entity")
            if not name: continue
            entity = {
                "entity_id":r.get("entity_id") or r.get("id"),
                "name":str(name).strip(),
                "province":r.get("province",""),
                "lat":r.get("lat") if r.get("lat") is not None else r.get("latitude"),
                "lon":r.get("lon") if r.get("lon") is not None else (r.get("lng") if r.get("lng") is not None else r.get("longitude")),
                "entity_type":r.get("entity_type") or r.get("type"),
                "description":r.get("description") or r.get("summary") or "",
            }
            entity = _attach_index_coordinates(entity, coordinate_index)
            # Keep absent coordinates absent; downstream planners distinguish
            # unresolved coordinates from explicit numeric values.
            if entity.get("lat") is None:
                entity.pop("lat", None)
            if entity.get("lon") is None:
                entity.pop("lon", None)
            inferred_type = EntityCapabilityEngine().classify(
                entity["name"], entity.get("entity_type"),
                description=entity.get("description", ""),
            ).get("entity_type", "UNKNOWN")
            if inferred_type != "UNKNOWN":
                entity["entity_type"] = inferred_type
            elif _valid_coordinates(entity.get("lat"), entity.get("lon")):
                # A uniquely geocoded, coordinate-backed entity is a place,
                # not an unknown object. More specific keyword classification
                # above always takes precedence.
                entity["entity_type"] = "PLACE"
            candidates.append(entity)
    seen=set(); result=[]
    for e in candidates:
        key=str(e.get("entity_id") or e["name"]).casefold()
        if key and key not in seen:
            seen.add(key); result.append(e)
    return result

# Beta 3.0: research exact entity/topic gaps through the existing evidence
# pipeline. No change to the locked recognition/cognition/synthesis contracts.
TYPED_DOMAINS={"topic:01":"GEOGRAPHY","topic:02":"GEOGRAPHY","topic:04":"GEOGRAPHY",
    "topic:09":"HISTORY","topic:10":"HISTORY","topic:11":"HISTORY","topic:15":"HISTORY",
    "topic:16":"HISTORY","topic:18":"CULTURE","topic:19":"FESTIVAL","topic:20":"CULTURE",
    "topic:21":"CULTURE","topic:22":"CULTURE","topic:23":"CULTURE","topic:25":"CULTURE",
    "topic:26":"FOOD","topic:27":"ARCHITECTURE"}
TYPED_PLACE_TOPICS=("topic:01","topic:09","topic:16","topic:18","topic:26","topic:27")

# Conservative initial allowlist: only public historical/cultural facts about
# identified civilian subjects. Not every taxonomy facet is an automatic
# research target. No change to source access, task cap or publication policy.
TYPED_DEEP_BY_TYPE={
    "ARCHAEOLOGICAL_CULTURE":("topic:09/archaeological_cultures",),
    "DYNASTY":("topic:11/capitals","topic:11/institutions",),
    "FOOD":("topic:26/origin","topic:26/food_heritage",),
    "FESTIVAL":("topic:19/festival_origin","topic:19/festival_meaning",),
    "BELIEF":("topic:20/belief_history",),
    "PAGODA":("topic:21/site_origin","topic:21/temple_architecture",),
    "TEMPLE":("topic:21/site_origin","topic:21/temple_architecture",),
    "COMMUNAL_HOUSE":("topic:21/site_origin","topic:21/temple_architecture",),
}

def plan_typed_gaps(orch, *, cap, now=None, entities=None, claims=None, include_deep=False):
    """Bounded candidate-only pilot; exact IDs, no user text or new warehouse.

    Pending administrative identities and ambiguous canonical names are excluded.
    At most one task per entity per cycle. Open tasks cool down for 24 hours.
    No claim is published from this task without separate curator review.
    """
    from datetime import datetime, timezone, timedelta
    from knowledge_recognition import build_index, normalize, taxonomy, deep_facets
    from knowledge_layer import load_typed_claims
    from knowledge_synthesis import collect_facet
    from collections import defaultdict
    now=now or datetime.now(timezone.utc)
    if cap<=0: return [], {"eligible_gaps":0,"cooldown":0,"scheduled":0,"policy":"CANDIDATE_REVIEW_ONLY"}
    if entities is None:
        index,_=build_index()
        unique={}
        for aliases in index[False].values():
            for eid,row in aliases.items():
                if len(index[False].get(normalize(row["name"]),{}))!=1: continue
                if row.get("recognition_status")=="CATALOG" or (row.get("topics") and row.get("recognition_status")!="PENDING_OFFICIAL_RECONCILIATION"):
                    unique[eid]=row
        entities=list(unique.values())
    claims=load_typed_claims() if claims is None else claims
    claim_index=defaultdict(list)
    for row in claims:
        if row.get("status")=="VERIFIED" and not row.get("valid_to") and row.get("sources") and any(isinstance(p,dict) and p.get("source") for p in row.get("provenance") or []):
            claim_index[(row.get("entity_id"),row.get("topic_id"))].append(row)
    labels={r["id"]:r["label"] for r in taxonomy()}
    deep_by_id={r["id"]:r for r in deep_facets()} if include_deep else {}
    questions=[]; seen=set(); cooled=0; eligible=0
    for entity in sorted(entities,key=lambda e:e["entity_id"]):
        eid=entity["entity_id"]; name=entity["name"]
        if entity.get("recognition_status")=="PENDING_OFFICIAL_RECONCILIATION": continue
        topics=entity.get("topics") or (TYPED_PLACE_TOPICS if entity.get("recognition_status")=="CATALOG" else ())
        # Only explicit entity-type matches may generate a deep task.
        # Never fan out 266 facets across all entities.
        extra=TYPED_DEEP_BY_TYPE.get(entity.get("entity_type"),()) if include_deep else ()
        for topic in dict.fromkeys([*topics,*extra]):
            facet=deep_by_id.get(topic)
            parent=facet["parent_topic_id"] if facet else topic
            if parent not in TYPED_DOMAINS or (not facet and topic not in labels) or (eid,topic) in seen: continue
            if facet and (not facet.get("source_ids") or topic not in extra): continue
            label=facet["label"] if facet else labels[topic]
            seen.add((eid,topic))
            facts,conflicts=collect_facet(claim_index[(eid,topic)],lambda r:r["value"].strip() if isinstance(r.get("value"),str) else "",topic)
            if facts and not conflicts and all(f.get("source_urls") for f in facts): continue
            eligible+=1
            province=str(entity.get("province") or "").strip()
            subject=name+(" ("+province+")" if province and province not in name else "")
            q={"question_id":"typed-gap-v3:"+eid+":"+topic,"entity_id":eid,"entity":name,
               "entity_type":entity.get("entity_type"),"province":province,"domain":TYPED_DOMAINS[parent],
               "question":f"{label} của {subject} — nguồn và dữ kiện kiểm chứng là gì?",
               "status":"OPEN","topic_id":topic,"typed_research_review_required":True}
            prior=orch.completion_ledger.get(q)
            observed=None
            if prior and prior.get("observed_at"):
                try: observed=datetime.fromisoformat(prior["observed_at"].replace("Z","+00:00"))
                except (ValueError,TypeError): pass
            if observed is not None and observed.tzinfo is not None and now-observed<timedelta(hours=24):
                cooled+=1;continue
            # Candidate review is a separate pending gate, not a published
            # fact. Hold collected evidence for a curator; retry genuinely
            # unresolved or revoked published topics after the cooldown.
            if prior and prior.get("status")=="COMPLETED" and prior.get("evidence_status")=="CANDIDATE_REVIEW": continue
            questions.append((observed or datetime.min.replace(tzinfo=timezone.utc),q))
    # Fairness: never attempted first, then oldest attempt, then stable IDs.
    questions.sort(key=lambda item:(item[0],item[1]["question_id"]))
    selected=[]; used=set()
    for _,q in questions:
        if q["entity_id"] in used: continue
        used.add(q["entity_id"]);selected.append(q)
        if len(selected)>=cap: break
    tasks=orch.research.plan(selected,max_tasks=cap)
    by_id={q["question_id"]:q for q in selected}
    for task in tasks:
        topic=by_id[task["question_id"]]["topic_id"]
        task.update(topic_id=topic,typed_research_review_required=True)
    return tasks,{"eligible_gaps":eligible,"cooldown":cooled,"scheduled":len(tasks),
                  "deep_scheduled":sum(t["topic_id"] in deep_by_id for t in tasks),
                  "policy":"CANDIDATE_REVIEW_ONLY"}

def main():
    policy=research_policy()
    runtime=policy.get("runtime", {}) if isinstance(policy.get("runtime"), dict) else {}
    entities=discover_entities()
    orch=IntelligenceOrchestrator(BASE)
    result=orch.build_cycle(
        entities,
        limit_per_entity=int(runtime.get("question_limit_per_entity", 20)),
        max_tasks=int(runtime.get("max_tasks_per_cycle", 10000)),
    )
    execution_cap=max(1,int(__import__("os").environ.get("HDVIA_RESEARCH_EXECUTION_CAP",str(runtime.get("execute_tasks_per_cycle",24)))))
    review_tasks, review_rows, review_prior = poi_review_queue.plan(BASE, entities, orch.completion_ledger, max(1,execution_cap*3//4))
    # Explicit opt-in until regression and live review are complete.
    # Reuse the existing execution cap; no extra calls or scheduled workflow.
    deep_enabled=__import__("os").environ.get("HDVIA_DEEP_LEARNING_ENABLED","0")=="1"
    typed_tasks, typed_report = plan_typed_gaps(orch,cap=execution_cap//4,include_deep=deep_enabled)
    result["typed_learning"]=typed_report
    research=result["research"]
    review_ids={t["task_id"] for t in review_tasks}
    typed_ids={t["task_id"] for t in typed_tasks}
    research["tasks"]=review_tasks+typed_tasks+[t for t in research.get("tasks",[]) if t["task_id"] not in review_ids|typed_ids]
    result["execution"]=orch.execute_research_cycle(
        result,
        max_tasks=execution_cap,
        source_limit=int(__import__("os").environ.get("HDVIA_RESEARCH_SOURCE_LIMIT",str(runtime.get("source_limit_per_task",5))))
    )
    result["poi_review_queue"]=poi_review_queue.persist(BASE, review_rows, review_prior, review_tasks, result["execution"])
    result["entities_scanned"]=len(entities)
    result["poi_candidates_loaded"]=sum(1 for entity in entities if entity.get("candidate_id"))
    result["candidate_research_scope"]="ALL_UNRESOLVED_AND_CURATOR_REVIEWED_CANDIDATES; IDENTITY_AND_CURATOR_PUBLICATION_GATE_ACTIVE"
    # Persist a compact operational report, not the entire 10k-task queue or raw provider payloads.
    research=result.get("research") or {}
    all_tasks=list(research.pop("tasks",[]) or [])
    preview_limit=int(runtime.get("task_preview_limit",50))
    research["total_tasks"]=len(all_tasks)
    research["task_preview"]=[{k:t.get(k) for k in ("task_id","candidate_id","entity_id","entity","domain","question","status")} for t in all_tasks[:preview_limit]]
    research["tasks_truncated"]=len(all_tasks)>preview_limit
    execution=result.get("execution") or {}
    execution_fields=("ok","executed_tasks","skipped_completed_tasks","remembered_claims","verified_claims","candidate_claims","promoted_claims","followup_questions","next_research_tasks","knowledge_sync_events","evidence_records_written","loop_state","internet_acquisition")
    result["execution"]={k:execution.get(k) for k in execution_fields if k in execution}
    for key in ("capability_profiles","context_profiles","relationships","temporal_profiles"):
        result.pop(key,None)
    path=BASE/"data"/"acquisition"/"autonomous_learning_loop.json"
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps({k:result[k] for k in ("ok","version","loop","questions","research","execution","entities_scanned","poi_candidates_loaded","typed_learning") if k in result},ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
