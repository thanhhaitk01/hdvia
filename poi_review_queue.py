"""Bounded, rotating POI identity-research queue; never grants publication rights."""
from pathlib import Path
import json
from question_brain import qid
from research_brain import ResearchBrain

def _read(path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback

def plan(root, entities, ledger, limit):
    root = Path(root)
    state = _read(root/"data/acquisition/poi_review_queue.json", {})
    catalog = _read(root/"data/warehouse/poi_name_candidates_v1.json", {})
    rows = {str(r["candidate_id"]):r for r in catalog.get("candidates", [])
            if isinstance(r, dict) and r.get("candidate_id")}
    eligible = {str(e["candidate_id"]):e for e in entities if e.get("candidate_id")}
    ids = sorted(eligible)
    # Resume after the last scanned ID, including when the catalog grows.
    cursor = str(state.get("cursor") or "")
    ordered = [i for i in ids if i > cursor] + [i for i in ids if i <= cursor]
    tasks = []
    for cid in ordered:
        if len(tasks) >= max(0, limit):
            break
        entity = eligible[cid]
        name = entity["name"]
        question = f"{name} nằm chính xác ở đâu, thuộc đơn vị hành chính nào theo danh mục hiện hành, và nguồn nào xác nhận tên và loại địa điểm?"
        q = {**entity, "entity":name, "domain":"GEOGRAPHY", "question":question,
             "question_id":qid(cid,"GEOGRAPHY",question), "status":"OPEN"}
        task = ResearchBrain().plan([q], max_tasks=1)[0]
        if not ledger.is_completed(task):
            tasks.append(task)
    return tasks, rows, state

def persist(root, rows, prior, tasks, execution):
    root = Path(root)
    path = root/"data/acquisition/poi_review_queue.json"
    results = {str(x.get("task_id")):x for x in execution.get("collected", [])
               if isinstance(x, dict)}
    entries = dict(prior.get("entries") or {})
    cursor = prior.get("cursor")
    for task in tasks:
        result = results.get(task["task_id"])
        if not result:
            continue
        cid = task["candidate_id"]
        pipeline = result.get("internet_pipeline") or {}
        evidence = pipeline.get("evidence") or {}
        promotion = pipeline.get("promotion") or {}
        status = ("VERIFIED_EVIDENCE_AWAITING_IDENTITY_REVIEW"
                  if promotion.get("reason") == "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"
                  else "EVIDENCE_COLLECTED" if evidence.get("selected")
                  else "RETRY_SOURCE_UNAVAILABLE" if evidence.get("status") == "LIVE_UNAVAILABLE"
                  else "RESEARCH_PENDING")
        entries[cid] = {"status":status,
                        "evidence_status":evidence.get("status"),
                        "attempts":int(entries.get(cid, {}).get("attempts", 0))+1}
        cursor = cid
    # All observations remain visible, including explicit holds; no alias is deleted.
    out = {}
    for cid, row in rows.items():
        hold = any(str(row.get(k) or "").startswith("HOLD_") for k in
                   ("candidate_status","identity_resolution_status","type_assignment_status"))
        out[cid] = {"name":row.get("canonical_name_candidate"),
                    **entries.get(cid, {"status":"WAITING_RESEARCH","attempts":0})}
        if hold:
            out[cid]["status"] = "HOLD_IDENTITY_REVIEW"
        out[cid]["publication_status"] = row.get("publication_status","NOT_PUBLISHED")
    counts = {}
    for entry in out.values():
        status = entry["status"]
        counts[status] = counts.get(status, 0)+1
    payload = {"version":"1.0.0","cursor":cursor,"total_candidates":len(out),
               "counts":counts,"entries":out,
               "policy":"Research evidence is not publication approval; canonical identity and provenance gates remain active."}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
    tmp.replace(path)
    return {"total_candidates":len(out),"counts":counts,"cursor":cursor}
