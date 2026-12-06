"""Three bounded POI research lanes. Evidence collection never grants publication rights."""
from pathlib import Path
import json
from question_brain import qid
from research_brain import ResearchBrain

LANES = {
    "IDENTITY": ("Tên chính thức, tên khác và loại thực thể của {name} là gì?",
                 ("wikidata", "wikipedia", "openstreetmap")),
    "ADMIN": ("{name} nằm ở đâu và thuộc xã/phường, tỉnh/thành hiện hành nào?",
              ("openstreetmap", "open_meteo_geocoding", "wikidata")),
    "INDEPENDENT": ("Nguồn độc lập nào xác nhận định danh và vị trí của {name}?",
                    ("openstreetmap", "wikidata", "wikipedia", "wikivoyage")),
}

def _read(path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback

def _held(row):
    return any(str(row.get(k) or "").upper().startswith("HOLD_") for k in
               ("candidate_status","identity_resolution_status","type_assignment_status"))

def plan(root, entities, ledger, limit):
    root = Path(root)
    state = _read(root/"data/acquisition/poi_review_queue.json", {})
    catalog = _read(root/"data/warehouse/poi_name_candidates_v1.json", {})
    rows = {str(r["candidate_id"]):r for r in catalog.get("candidates", [])
            if isinstance(r, dict) and r.get("candidate_id")}
    eligible = {str(e["candidate_id"]):e for e in entities if e.get("candidate_id")
                and not _held(e) and not _held(rows.get(str(e["candidate_id"]), {}))
                and rows.get(str(e["candidate_id"]), {}).get("publication_status") != "PUBLISHED"}
    ids = sorted(eligible)
    cursors = state.get("cursors") or {}
    tasks = []
    budget = max(0, int(limit))
    if not ids or not budget:
        return tasks, rows, state
    # Independent rotating cursors and round-robin lanes avoid starvation.
    lanes = list(LANES)
    planned = {lane:[] for lane in lanes}
    for i, lane in enumerate(lanes):
        template, sources = LANES[lane]
        cursor = str(cursors.get(lane) or "")
        ordered = [cid for cid in ids if cid > cursor] + [cid for cid in ids if cid <= cursor]
        if not cursor:
            offset = len(ids)*i//len(lanes)
            ordered = ids[offset:]+ids[:offset]
        for cid in ordered:
            entity = eligible[cid]
            name = entity["name"]
            question = template.format(name=name)
            q = {**entity,"entity":name,"domain":"GEOGRAPHY","question":question,
                 "question_id":qid(cid,"GEOGRAPHY",question),"status":"OPEN"}
            task = ResearchBrain().plan([q],max_tasks=1)[0]
            # A resolved research question still does not approve a POI.
            if ledger.is_completed(task):
                continue
            task["review_lane"] = lane
            task["review_source_allowlist"] = list(sources)
            planned[lane].append(task)
            if len(planned[lane]) >= budget:
                break
    # Rotate the first lane too, so tiny budgets don't starve other lanes.
    start = int(state.get("next_lane") or 0) % len(lanes)
    lanes = lanes[start:]+lanes[:start]
    while len(tasks) < budget and any(planned.values()):
        for lane in lanes:
            if planned[lane] and len(tasks) < budget:
                tasks.append(planned[lane].pop(0))
    return tasks, rows, state

def persist(root, rows, prior, tasks, execution):
    path = Path(root)/"data/acquisition/poi_review_queue.json"
    results = {str(x.get("task_id")):x for x in execution.get("collected", [])
               if isinstance(x,dict)}
    entries = dict(prior.get("entries") or {})
    cursors = dict(prior.get("cursors") or {})
    executed = 0
    for task in tasks:
        result = results.get(task["task_id"])
        if not result:
            continue
        cid, lane = task["candidate_id"], task["review_lane"]
        pipeline = result.get("internet_pipeline") or {}
        evidence = pipeline.get("evidence") or {}
        promotion = pipeline.get("promotion") or {}
        conflict = bool(evidence.get("conflicts"))
        verified = evidence.get("status") == "VERIFIED" and int(evidence.get("source_families") or 0) >= 2 and not conflict
        status = ("CONFLICT_REVIEW" if conflict else
                  "VERIFIED_CLAIM" if verified else
                  "EVIDENCE_COLLECTED" if evidence.get("selected") else
                  "RETRY_SOURCE_UNAVAILABLE" if evidence.get("status") == "LIVE_UNAVAILABLE" else "RESEARCH_PENDING")
        item = entries.setdefault(cid,{})
        lane_results = item.setdefault("lanes",{})
        previous = lane_results.get(lane,{})
        lane_results[lane] = {"status":status,"evidence_status":evidence.get("status"),
                              "source_families":evidence.get("source_families",0),
                              "attempts":int(previous.get("attempts",0))+1,
                              "promotion_reason":promotion.get("reason")}
        item["attempts"] = int(item.get("attempts",0))+1
        cursors[lane] = cid
        executed += 1
    out, counts, lane_counts = {}, {}, {lane:{} for lane in LANES}
    for cid,row in rows.items():
        prior_entry = entries.get(cid,{})
        lane_results = prior_entry.get("lanes",{})
        statuses = [lane_results.get(lane,{}).get("status","WAITING_RESEARCH") for lane in LANES]
        if _held(row):
            status = "HOLD_IDENTITY_REVIEW"
        elif row.get("publication_status") == "PUBLISHED":
            status = "PUBLISHED"
        elif "CONFLICT_REVIEW" in statuses:
            status = "CONFLICT_REVIEW"
        elif all(s == "VERIFIED_CLAIM" for s in statuses):
            status = "THREE_LANES_REVIEW_READY"
        elif any(s != "WAITING_RESEARCH" for s in statuses):
            status = "RESEARCH_IN_PROGRESS"
        else:
            status = "WAITING_RESEARCH"
        out[cid] = {"name":row.get("canonical_name_candidate"),"status":status,
                    "attempts":prior_entry.get("attempts",0),"lanes":lane_results,
                    "publication_status":row.get("publication_status","NOT_PUBLISHED")}
        counts[status] = counts.get(status,0)+1
        for lane,s in zip(LANES,statuses):
            key = "HOLD_IDENTITY_REVIEW" if _held(row) else s
            lane_counts[lane][key] = lane_counts[lane].get(key,0)+1
    next_lane = (int(prior.get("next_lane") or 0)+executed)%len(LANES)
    payload = {"version":"2.0.0","cursors":cursors,"next_lane":next_lane,
               "total_candidates":len(out),"counts":counts,"lane_counts":lane_counts,"entries":out,
               "policy":"Three verified claims only make a candidate review-ready. Canonical identity, administrative containment, independent provenance and publication approval still required."}
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(path)
    return {k:payload[k] for k in ("total_candidates","counts","lane_counts","cursors","next_lane")}
