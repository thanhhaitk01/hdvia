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

def build_plan(root=ROOT, coverage_path="data/qa/phase2_coverage_v6.json"):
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
            "state":"CANDIDATE_REFERENCES_NEED_REVIEW" if refs else "NEEDS_SOURCE_RESEARCH",
            "publication_authorized":False})
    tasks.sort(key=lambda r:(not bool(r["candidate_references"]),r["topic_id"],r["entity_id"]))
    by_source=collections.Counter(s for r in tasks for s in r["source_bundle_ids"])
    return {"version":"phase2-bulk-1","scope":"RESEARCH_PLAN_AND_CANDIDATE_REFERENCES_NOT_VERIFIED_FACTS",
        "total_tasks":len(tasks),"candidate_reference_cells":sum(bool(r["candidate_references"]) for r in tasks),
        "unresolved_cells":sum(not r["candidate_references"] for r in tasks),
        "source_bundle_task_counts":dict(by_source),"verified_cells_added":0,
        "source_snapshot_sha256":hashlib.sha256((root/"data/qa/phase2_heritage_candidates.json").read_bytes()).hexdigest(),
        "tasks":tasks}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    out=build_plan()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in out.items() if k!="tasks"},ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
