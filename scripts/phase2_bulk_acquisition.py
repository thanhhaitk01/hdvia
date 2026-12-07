"""Phase 2 source-first bulk research. Candidate metadata only; never write the runtime warehouse."""
from __future__ import annotations
import argparse
import collections
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def read(root, name):
    return json.loads((root / name).read_text(encoding="utf-8"))

def build_plan(root=ROOT, coverage_path="data/qa/phase2_coverage_v11.json"):
    matrix = read(root, coverage_path)["records"]
    provinces = { "adm:"+p["code"]:p for p in read(root,"data/province_catalog_2026.json")["provinces"] }
    topics = {t["id"]:t for t in read(root,"data/knowledge_taxonomy_v3.json")["topics"]}
    registry=read(root,"data/qa/phase2_source_bundles.json")["sources"]
    snapshot=read(root,"data/qa/phase2_heritage_candidates.json")
    assert len(provinces)==34 and len(topics)==40
    assert len(matrix)==len({(r["entity_id"],r["topic_id"]) for r in matrix})==1360
    hints=collections.defaultdict(list)
    for r in snapshot["records"]:
        if r.get("publication_authorized") is not False or r.get("review_status")!="CANDIDATE_REVIEW":
            raise ValueError("Unexpected publication state in source candidate snapshot")
        if r.get("topic_id") not in topics:
            continue
        for p in r["province_links"]:
            if p["entity_id"] not in provinces:
                raise ValueError("Unknown provincial identity")
            hints[p["entity_id"],r["topic_id"]].append({
                "source_row":r["source_row"],"title":r["title"],"decision":r["decision"],
                "source_url":r["source_url"],"historical_province":p["historical_province"]})
    # Keep candidate data separate from the runtime warehouse and from heritage
    # reference counts so historical audit results remain reproducible.
    population_candidates = read(root,"data/qa/phase2_coverage_v6.json")["population_candidates"]
    population_by_cell = {}
    for candidate in population_candidates:
        if candidate.get("publication_authorized") is not False or candidate.get("status")!="CANDIDATE_REVIEW":
            raise ValueError("Unexpected publication state in population candidate snapshot")
        cell=(candidate["entity_id"],"topic:31")
        if cell in population_by_cell or cell[0] not in provinces:
            raise ValueError("Duplicate or unknown population candidate identity")
        population_by_cell[cell]=candidate
    depth_tasks=[]
    for row in matrix:
        if row["state"]=="NEEDS_SOURCE_RESEARCH" or row.get("independent_depth_accepted") is True:
            continue
        eid,topic=row["entity_id"],row["topic_id"]
        depth_tasks.append({
            "task_id":"phase2-depth:"+eid+":"+topic,
            "entity_id":eid,"province":provinces[eid]["name"],
            "topic_id":topic,"topic":topics[topic]["label"],
            "existing_knowledge_ids":row["knowledge_ids"],
            "prior_state":row["state"],
            "source_bundle_ids":[s["id"] for s in registry if topic.split(":")[1] in s["topics"]],
            "review_requirements":["Đối chiếu nguồn có thẩm quyền và thời điểm dữ kiện",
                "Xác minh phạm vi địa phương trước và sau sắp xếp",
                "Bổ sung chiều sâu chủ đề và phân biệt dữ kiện với diễn giải",
                "Kiểm thử câu trả lời thực tế; chưa tự động nghiệm thu"],
            "publication_authorized":False})
    depth_tasks.sort(key=lambda r:(r["topic_id"],r["entity_id"]))
    tasks=[]
    for row in matrix:
        if row["state"]!="NEEDS_SOURCE_RESEARCH":
            continue
        eid,topic=row["entity_id"],row["topic_id"]
        p,t=provinces[eid],topics[topic]
        sources=[s["id"] for s in registry if topic.split(":")[1] in s["topics"]]
        refs=hints[eid,topic]
        tasks.append({"task_id":"phase2-bulk:"+eid+":"+topic,"entity_id":eid,
            "province":p["name"],"topic_id":topic,"topic":t["label"],
            "historical_names":p["formed_from"],
            "source_bundle_ids":sources,
            "question":("Dữ kiện công khai về ranh giới hành chính và chủ quyền, không thu thập thông tin quân sự hoặc an ninh hoạt động." if topic=="topic:34" else "Tìm dữ kiện có nguồn chính thức về "+t["label"]+" của "+p["name"]+"."),
            "candidate_references":refs,
            "population_candidate":population_by_cell.get((eid,topic)),
            "state":"CANDIDATE_REFERENCES_NEED_REVIEW" if refs else "NEEDS_SOURCE_RESEARCH",
            "publication_authorized":False})
    tasks.sort(key=lambda r:(not bool(r["candidate_references"] or r["population_candidate"]),r["topic_id"],r["entity_id"]))
    research_cells={(r["entity_id"],r["topic_id"]) for r in tasks}
    depth_cells={(r["entity_id"],r["topic_id"]) for r in depth_tasks}
    accepted_cells={(r["entity_id"],r["topic_id"]) for r in matrix if r.get("independent_depth_accepted") is True}
    if research_cells & depth_cells or (research_cells | depth_cells) & accepted_cells or len(research_cells | depth_cells | accepted_cells)!=1360:
        raise ValueError("Coverage review queue does not partition the matrix")
    by_source=collections.Counter(s for r in tasks for s in r["source_bundle_ids"])
    return {"version":"phase2-bulk-1","scope":"RESEARCH_PLAN_AND_CANDIDATE_REFERENCES_NOT_VERIFIED_FACTS",
        "total_tasks":len(tasks),"candidate_reference_cells":sum(bool(r["candidate_references"]) for r in tasks),
        "unresolved_cells":sum(not r["candidate_references"] for r in tasks),
        "source_bundle_task_counts":dict(by_source),"verified_cells_added":0,
        "source_snapshot_sha256":hashlib.sha256((root/"data/qa/phase2_heritage_candidates.json").read_bytes()).hexdigest(),
        "population_candidate_cells":sum(r["population_candidate"] is not None for r in tasks),
        "depth_review_task_count":len(depth_tasks),"independent_accepted_cells":len(accepted_cells),
        "total_review_queue":len(tasks)+len(depth_tasks),
        "depth_review_tasks":depth_tasks,"tasks":tasks}
def build_current_handoff(root=ROOT):
    """Separate remaining research from candidate review without changing the frozen coverage audit."""
    baseline=build_plan(root)
    latest=read(root,"data/qa/phase2_multi_source_candidate_batch_v11.json")
    registry=read(root,"data/qa/phase2_remaining_source_registry_v1.json")
    deep=read(root,"data/knowledge_deep_facets_v1.json")
    stat=read(root,"data/qa/phase2_statistical_facet_reference_v1.json")
    sources={s["id"] for s in deep["sources"]}
    remaining_list=[(eid,g["topic_id"]) for g in latest["remaining_by_topic"] for eid in g["remaining_entity_ids"]]
    remaining=set(remaining_list)
    original={(r["entity_id"],r["topic_id"]) for r in baseline["tasks"]}
    if len(remaining_list)!=len(remaining) or not remaining<=original:
        raise ValueError("Invalid current gap ledger")
    if len(remaining)!=latest["summary"]["remaining_without_candidate"]:
        raise ValueError("Gap ledger count mismatch")
    by_topic={g["topic_id"]:g["source_ids"] for g in registry["groups"]}
    facets=collections.defaultdict(list)
    for f in deep["facets"]:
        if not f["source_ids"] or not set(f["source_ids"])<=sources:
            raise ValueError("Invalid deep source route")
        facets[f["parent_topic_id"]].append(f["id"])
    stat_index=collections.defaultdict(list)
    for r in stat["records"]:
        if r["publication_authorized"] is not False or r["facet_id"] not in facets[r["topic_id"]]:
            raise ValueError("Invalid statistical reference")
        stat_index[(r["entity_id"],r["topic_id"])].append(r)
    new_refs=collections.defaultdict(list)
    batches=[read(root,"data/qa/phase2_multi_source_candidate_batch_v4.json"),
             read(root,"data/qa/phase2_multi_source_candidate_batch_v5.json"),
             read(root,"data/qa/phase2_multi_source_candidate_batch_v6.json"),
             read(root,"data/qa/phase2_multi_source_candidate_batch_v7.json"),
             read(root,"data/qa/phase2_multi_source_candidate_batch_v8.json"),
             read(root,"data/qa/phase2_multi_source_candidate_batch_v9.json"),
             read(root,"data/qa/phase2_multi_source_candidate_batch_v10.json"),latest]
    for batch in batches:
        for r in batch["records"]:
            if r.get("publication_authorized") is not False or r["facet_id"] not in facets[r["topic_id"]]:
                raise ValueError("Invalid staged historical reference")
            new_refs[(r["entity_id"],r["topic_id"])].append(r)
    bulk=read(root,"data/qa/phase2_bulk_register_cross_reference_v1.json")
    bulk_refs=collections.defaultdict(list)
    for r in bulk["records"]:
        cell=(r["entity_id"],r["topic_id"])
        if cell not in original or r.get("publication_authorized") is not False:
            raise ValueError("Invalid bulk register reference")
        bulk_refs[cell].append(r)
    research=[]; candidate_review=[]
    for row in baseline["tasks"]:
        cell=(row["entity_id"],row["topic_id"])
        item={**row,"deep_facet_ids":facets[row["topic_id"]],
              "source_registry_ids":by_topic.get(row["topic_id"],[]),
              "statistical_facet_references":stat_index[cell],
              "current_batch_references":new_refs[cell],
              "bulk_register_references":bulk_refs[cell]}
        if cell in remaining:
            if not item["source_registry_ids"] or not set(item["source_registry_ids"])<=sources:
                raise ValueError("Remaining gap has no valid source route")
            item["state"]="NEEDS_SOURCE_RESEARCH"
            research.append(item)
        else:
            item["state"]="CANDIDATE_REVIEW_REQUIRED"
            candidate_review.append(item)
    research.sort(key=lambda r: (not bool(r["bulk_register_references"]),r["topic_id"],r["entity_id"]))
    depth=baseline["depth_review_tasks"]
    accepted=baseline["independent_accepted_cells"]
    if len(research)+len(candidate_review)+len(depth)+accepted!=1360:
        raise ValueError("Current handoff does not partition baseline")
    return {"version":"phase2-current-handoff-1","scope":"CANDIDATE_LEDGER_ONLY_NOT_INDEPENDENT_ACCEPTANCE",
            "research_count":len(research),"candidate_review_count":len(candidate_review),
            "depth_review_count":len(depth),"accepted_count":accepted,
            "statistical_reference_count":len(stat["records"]),
            "bulk_register_reference_count":len(bulk["records"]),
            "bulk_register_gap_cells":sum(bool(v) for k,v in bulk_refs.items() if k in remaining),
            "research_tasks":research,"candidate_review_tasks":candidate_review,
            "depth_review_tasks":depth,"publication_authorized":False,
            "limitations":"Uses staged candidate ledger; prior source-access labels are not independent proof of retrieval. Sources and exact facts still require verification. Does not update runtime or certify coverage."}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--current-handoff",action="store_true")
    args=p.parse_args()
    out=build_current_handoff() if args.current_handoff else build_plan()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in out.items() if k not in {"tasks","research_tasks","candidate_review_tasks","depth_review_tasks"}},ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
