"""HDVIA BETA 2.1/2.4 scheduled autonomous learning loop."""
from __future__ import annotations
import json
from pathlib import Path
import re
import unicodedata
from intelligence_orchestrator import IntelligenceOrchestrator
from entity_capability_engine import EntityCapabilityEngine
import poi_review_queue
import recognition_gap_queue
from scripts.audit_recognition_knowledge import inventory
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

def legacy_smart_scope_review(root, items):
    """Join held smart-profile refresh keys to local identity leads, never bind them."""
    from collections import Counter, defaultdict
    from knowledge_recognition import build_index, normalize
    keys = sorted({r["knowledge_key"] for r in items if isinstance(r, dict)
                   and r.get("task_type") == "KNOWLEDGE_REFRESH"
                   and isinstance(r.get("knowledge_key"), str)
                   and r["knowledge_key"].startswith("smart:")
                   and not all(isinstance(r.get(k), str) and r[k].strip()
                               for k in ("entity_id", "entity", "question"))})
    if not keys:
        return {"total": 0, "states": {}, "rows": [], "publication_authorized": False}
    path = Path(root) / "data/warehouse/smart_knowledge_cache.json"
    cache = load(path, {})
    profiles = cache.get("profiles", {}) if isinstance(cache, dict) else {}
    by_key = defaultdict(list)
    if isinstance(profiles, dict):
        for profile in profiles.values():
            if isinstance(profile, dict) and isinstance(profile.get("name"), str) and profile["name"].strip():
                by_key["smart:" + profile["name"]].append(profile)
    index, _ = build_index()
    # The public recognizer intentionally distinguishes full administrative
    # names from tourism names. For *review only*, expose all exact short
    # administrative names as competing identity leads; do not alter search.
    admin_short = defaultdict(dict)
    prefixes = {"PROVINCE": ("tỉnh ", "thành phố "),
                "COMMUNE": ("xã ", "phường ", "đặc khu ")}
    for options in index[False].values():
        for eid, row in options.items():
            if not isinstance(row, dict):
                continue
            name = normalize(row.get("name"))
            for prefix in prefixes.get(row.get("entity_type"), ()):
                if name.startswith(prefix) and len(name) > len(prefix):
                    admin_short[name[len(prefix):]][eid] = row
                    break
    rows = []
    for key in keys:
        matches = by_key[key]
        leads = []
        if len(matches) == 1:
            profile = matches[0]
            # Exact local alias lookup; no accent-folding, no substring matching,
            # no borrowing provider coordinates or treating confidence as identity proof.
            name_key = normalize(profile["name"])
            options = {**index[False].get(name_key, {}), **admin_short.get(name_key, {})}
            leads = [{"entity_id": eid, "entity_type": row.get("entity_type"),
                      "name": row.get("name"), "recognition_status": row.get("recognition_status"),
                      "admin_context": row.get("admin_unit") or row.get("province")}
                     for eid, row in sorted(options.items()) if isinstance(row, dict)]
            state = ("HOLD_MULTIPLE_LOCAL_IDENTITIES" if len(leads) > 1 else
                     "HOLD_SINGLE_LOCAL_LEAD" if leads else "HOLD_NO_LOCAL_IDENTITY")
        else:
            state = "HOLD_PROFILE_MISSING" if not matches else "HOLD_DUPLICATE_PROFILE"
        rows.append({"knowledge_key": key, "profile_matches": len(matches),
                     "identity_lead_count": len(leads), "identity_leads": leads[:20],
                     "identity_leads_truncated": len(leads) > 20, "state": state,
                     "identity_verified": False, "question_review_required": True,
                     "execution_authorized": False, "source_read_authorized": False,
                     "publication_authorized": False})
    return {"total": len(rows), "states": dict(Counter(r["state"] for r in rows)),
            "rows": rows[:100], "rows_truncated": len(rows) > 100,
            "publication_authorized": False, "external_calls": 0}


def continuous_task_review_handoff(root, *, preview_limit=50):
    """Consume the candidate queue as exact review work, not entity discovery.

    The producer grants no source-read or publication authority. This receipt
    preserves task identity, reports missing scope and deduplicates replay.
    It does not start an executor or certify completion.
    """
    from collections import Counter
    from continuous_learning_worker import _task_key, _scope_incomplete, load_candidate_queue
    from knowledge_claims import explicit_topic_id
    queue = Path(root)/"data/acquisition/continuous_learning_candidates.json"
    items = load_candidate_queue(queue)["items"]
    rows = {}
    incomplete = duplicates = 0
    held = []
    for row in items:
        if not isinstance(row,dict) or row.get("task_type") not in {"KNOWLEDGE_GAP","KNOWLEDGE_REFRESH"}:
            continue
        key = _task_key(row)
        missing = [k for k in ("entity_id","entity","domain","question")
                   if not isinstance(row.get(k),str) or not row[k].strip()]
        if not key or missing:
            incomplete += 1
            held.append({"task_key":key or None,"knowledge_key":row.get("knowledge_key"),
                         "state":"HOLD_SCOPE_RECONCILIATION","missing_fields":missing,
                         "execution_authorized":False,"source_read_authorized":False})
            continue
        scope = {k:row[k] for k in ("task_type","task_id","question_id","parent_task_id",
                    "parent_question_id","national_scope_id","entity_id","entity","domain","question",
                    "topic_id","related_entity_id","depth_level","knowledge_key","reason","followup_reason","adaptive_generation","adaptive_seen_families", "adaptive_failed_families","required_claim_scopes")
                 if k in row}
        if row.get("topic_id") and not explicit_topic_id(row["topic_id"]):
            incomplete += 1
            held.append({"task_key":key,"knowledge_key":row.get("knowledge_key"),
                         "state":"HOLD_INVALID_TOPIC","missing_fields":[],
                         "execution_authorized":False,"source_read_authorized":False})
            continue
        if key in rows:
            duplicates += 1
            if _scope_incomplete(row):
                rows[key]["scope_incomplete"] = True
            continue
        rows[key] = {**scope,"task_key":key,"scope_incomplete":_scope_incomplete(row),
                     "state":"HOLD_EXACT_SCOPE_REVIEW" if scope.get("topic_id") or scope.get("required_claim_scopes") else "HOLD_TOPIC_RESOLUTION",
                     "review_only":True,"execution_authorized":False,"source_read_authorized":False,
                     "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False}
    return {"policy":"CONTINUOUS_EXACT_TASK_REVIEW_ONLY",
            "received":len(rows),"incomplete":incomplete,"duplicates":duplicates,
            "states":dict(Counter(r["state"] for r in rows.values())),
            "task_preview":list(rows.values())[:max(0,min(100,int(preview_limit)))],
            "held_preview":held[:max(0,min(100,int(preview_limit)))],
            "held_preview_truncated":len(held)>max(0,min(100,int(preview_limit))),
            "legacy_smart_scope_review":legacy_smart_scope_review(root, items),
            "execution_authorized":False,"publication_authorized":False,"external_calls":0}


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
            # Exact learning tasks have their own review handoff. Treating
            # them as generic entities would erase question/topic identity.
            if r.get("task_type") in {"KNOWLEDGE_GAP","KNOWLEDGE_REFRESH"}:
                continue
            # A retained provider profile without a local ID is not an entity
            # registry entry. Its refresh stays in the exact-scope review lane.
            if p.name == "smart_knowledge_cache.json" and not (r.get("entity_id") or r.get("id")):
                continue
            # Held national tasks are not independent entity-discovery
            # records. Reconstructing a generic entity here would erase
            # scope and review authorization before generating questions.
            if (r.get("national_scope_id") or
                    any(str(r.get(key) or "").startswith("national:")
                        for key in ("question_id", "parent_question_id"))):
                continue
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
    # Reserve a bounded slice of the existing budget; no new paid provider.
    gap_budget=execution_cap//4
    gap_tasks,gap_rows,gap_prior=recognition_gap_queue.plan(BASE,inventory(),orch.completion_ledger,gap_budget)
    review_tasks, review_rows, review_prior = poi_review_queue.plan(BASE, entities, orch.completion_ledger, max(1,execution_cap*3//4))
    research=result["research"]
    shadow_enabled=__import__("os").environ.get("HDVIA_RESEARCH_ADVISORY_SHADOW","0")=="1"
    if shadow_enabled:
        from research_advisory_bridge import plan_runtime_gaps, update_runtime_history, plan_alternate_sources, plan_reference_reads, plan_independent_identity_checks
        history_path=BASE/"data/acquisition/research_method_history.json"
        if history_path.exists():
            if history_path.stat().st_size>4000000:
                raise ValueError("Research history exceeds size limit")
            previous=json.loads(history_path.read_text(encoding="utf-8"))
        else:
            previous={}
        alternate_plan=plan_alternate_sources(gap_tasks,previous)
        result["research_alternate_source_plan"]=alternate_plan
        read_plan=plan_reference_reads(gap_tasks,previous)
        result["research_reference_read_plan"]=read_plan
        if __import__("os").environ.get("HDVIA_RESEARCH_ALTERNATE_ENABLED","0")=="1":
            # Reference reads and alternate searches share the same two
            # replacement slots, rather than adding new research tasks.
            selected={r["task_id"]:r["source_id"] for r in alternate_plan["rows"] if r["source_id"] is not None}
            reads={r["task_id"]:{"source_id":r["source_id"],"reference_id":r["reference_id"]} for r in read_plan["rows"]}
            remaining=2
            for task in gap_tasks:
                if remaining and task["task_id"] in reads:
                    task["research_reference_review"]=reads[task["task_id"]]
                    remaining-=1
            for task in gap_tasks:
                if remaining and task["task_id"] in selected and "research_reference_review" not in task:
                    task["research_alternate_source"]=selected[task["task_id"]]
                    remaining-=1
    priority_tasks=gap_tasks+review_tasks
    priority_ids={t["task_id"] for t in priority_tasks}
    retained=[]
    if getattr(orch.memory,"_shared",None) is not None:
        # Reserve at most one quarter of the same execution cap, rather
        # than increasing provider traffic. Preserve dedicated gap priority.
        retained=orch.retained_followup_batch(limit=min(100,execution_cap//4),exclude_ids=priority_ids)
    retained_ids={t["task_id"] for t in retained}
    split=max(len(gap_tasks),execution_cap-len(retained))
    research["tasks"]=priority_tasks[:split]+retained+priority_tasks[split:]+[
        t for t in research.get("tasks",[]) if t["task_id"] not in priority_ids|retained_ids]
    research["retained_followups_selected"]=len(retained)
    result["execution"]=orch.execute_research_cycle(
        result,
        max_tasks=execution_cap,
        source_limit=int(__import__("os").environ.get("HDVIA_RESEARCH_SOURCE_LIMIT",str(runtime.get("source_limit_per_task",5))))
    )
    result["poi_review_queue"]=poi_review_queue.persist(BASE, review_rows, review_prior, review_tasks, result["execution"])
    result["recognition_gap_queue"]=recognition_gap_queue.persist(BASE,gap_rows,gap_prior,gap_tasks,result["execution"])
    # Opt-in observational integration: no new source/provider calls, no
    # change to publication rules or the existing execution budget.
    if shadow_enabled:
        result["research_advisory_shadow"]=plan_runtime_gaps(gap_tasks,result["execution"])
        history=update_runtime_history(previous,result["research_advisory_shadow"])
        result["research_independent_identity_plan"]=plan_independent_identity_checks(gap_tasks,history)
        history_path.parent.mkdir(parents=True,exist_ok=True)
        temp=history_path.with_suffix(".tmp")
        temp.write_text(json.dumps(history,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        temp.replace(history_path)
        result["research_method_history"]={k:v for k,v in history.items() if k!="entries"}
    result["continuous_task_handoff"]=continuous_task_review_handoff(BASE)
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
    # Count observed work and consumer acknowledgements, not inferred
    # progress from queued tasks or emitted notifications.
    from collections import Counter
    completed=execution.get("collected") or []
    quality_states=Counter((item.get("evaluation") or {}).get("quality_state","UNREPORTED")
                           for item in completed)
    consumption_states=Counter(((item.get("internet_pipeline") or {}).get("consumer_check") or {}).get("status","NOT_CHECKED")
                               for item in completed)
    result["coordination_observed"]={"research_results":len(completed),
        "quality_states":dict(quality_states),"consumer_states":dict(consumption_states),
        "full_answer_gaps_closed":0,"ui_delivery_confirmed":False,
        "publication_authorized":False}
    execution_fields=("ok","stopped","executed_tasks","skipped_completed_tasks","skipped_busy_tasks","skipped_cooldown_tasks","skipped_held_tasks","skipped_duplicate_tasks","held_conflicting_task_ids","durably_queued_followups","remembered_claims","verified_claims","candidate_claims","promoted_claims","followup_questions","next_research_tasks","knowledge_sync_events","evidence_records_written","loop_state","internet_acquisition")
    result["execution"]={k:execution.get(k) for k in execution_fields if k in execution}
    for key in ("capability_profiles","context_profiles","relationships","temporal_profiles"):
        result.pop(key,None)
    path=BASE/"data"/"acquisition"/"autonomous_learning_loop.json"
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps({k:result[k] for k in ("ok","version","loop","questions","research","execution","entities_scanned","poi_candidates_loaded") if k in result},ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
