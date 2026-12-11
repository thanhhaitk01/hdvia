"""Read-only follow-up for unresolved related names; no alias or relation approval."""
import json
import os
from pathlib import Path
from collections import Counter
from selfqa_research_queue import digest, json_bytes, require
from selfqa_feedback_loop import offline

# Search alternatives are proposals. A matching substring or parent place
# is never a verified identity or a licence to create a new entity.
VARIANTS = {
    "Alexandre Yersin": ("Yersin","Bác sĩ Alexandre Yersin","Bác sĩ Yersin"),
    "cao nguyên Lâm Viên": ("Cao nguyên Lâm Viên","Cao nguyên Lang Biang","Lâm Viên"),
    "Duy Tân": ("Vua Duy Tân","Hoàng đế Duy Tân"),
    "thành cổ Châu Sa": ("Thành Châu Sa","Di tích thành cổ Châu Sa","Thành cổ Châu Sa Quảng Ngãi"),
    "Ba Tơ": ("Di tích Ba Tơ","Di tích khởi nghĩa Ba Tơ","Ba Tơ Quảng Ngãi"),
    "Sa Huỳnh": ("Văn hóa Sa Huỳnh","Di sản văn hóa Sa Huỳnh","Di tích văn hóa Sa Huỳnh"),
    "đầm An Khê": ("Đầm An Khê Sa Huỳnh","Đầm An Khê Quảng Ngãi"),
    "Thiên Ấn": ("Núi Thiên Ấn","Chùa Thiên Ấn","Thiên Ấn Quảng Ngãi"),
    "Cố đô Huế": ("Quần thể di tích Cố đô Huế","Di tích Cố đô Huế","Đại Nội Huế"),
}
SEASONAL = {
    "topic:03/seasonal_tourism": ("Mùa du lịch phù hợp","Thời điểm tham quan phù hợp","Tháng nào nên đi du lịch"),
    "topic:14/historical_administration": ("Địa giới và cấp hành chính lịch sử","Mốc thành lập đơn vị hành chính"),
}

def run():
    root=Path("qa-results")
    raw=(root/"selfqa-handoff.json").read_bytes()
    handoff=json.loads(raw)
    review_raw=(root/"selfqa-candidate-facet-review.json").read_bytes()
    review=json.loads(review_raw)
    target=os.environ["SELFQA_TARGET_SHA"]
    require(digest(raw)==os.environ["HANDOFF_SHA"]==review["handoff_sha256"],"Handoff mismatch")
    require(target==handoff["target_sha"]==handoff["checkout_sha"]==review["target_sha"],"Target mismatch")
    require(review["verified"]==review["published"]==review["retested"]==0,"Unexpected publication")
    require(review["ledger_sha256"]==digest((root/"selfqa-manual-candidate-ledger.jsonl").read_bytes()),"Ledger mismatch")
    source={}
    for row in review["rows"]:
        for rel in row.get("related_entity_review",[]):
            if rel["decision"]=="HOLD_RELATED_IDENTITY" or rel.get("candidate_id")==row["subject_entity_id"]:
                source.setdefault(rel["label"],[]).append({"task_id":row["task_id"],"claim_index":row["claim_index"],
                    "subject_entity_id":row["subject_entity_id"],"previous_candidate_id":rel.get("candidate_id")})
    output=[]
    topic_output=[]
    with offline():
        from knowledge_recognition import recognize, build_index, normalize, deep_facets
        index,_=build_index()
        for label,links in sorted(source.items()):
            trials=[]
            for variant in dict.fromkeys((label,*VARIANTS.get(label,()))):
                recognized=recognize(variant)
                # Require exact full alias lookup in addition to recognizer.
                # Distinguish partial hits, pending admin rows and ambiguity.
                exact=list(index[False].get(normalize(variant),{}).values())
                found=recognized["entities"]
                ids=[e["entity_id"] for e in found]
                exact_ids=[e["entity_id"] for e in exact]
                same_parent=bool(set(ids)&{l["subject_entity_id"] for l in links})
                strong=(recognized["status"]=="RECOGNIZED" and len(found)==1 and
                        len(exact)==1 and ids==exact_ids and not same_parent and
                        found[0].get("recognition_status")!="PENDING_OFFICIAL_RECONCILIATION")
                trials.append({"variant":variant,"status":recognized["status"],
                    "entities":[{k:e.get(k) for k in ("entity_id","name","entity_type","recognition_status")} for e in found],
                    "exact_alias_ids":exact_ids,"same_as_subject":same_parent,
                    "decision":"REVIEW_EXACT_ALIAS" if strong else "HOLD_IDENTITY_OR_SCOPE"})
            output.append({"label":label,"links":links,"trials":trials,
                           "identity_approved":False,"relation_approved":False})
        facets={r.get("id") or r.get("facet_id"):r for r in deep_facets()}
        for row in review["rows"]:
            if row["proposed_parent_topic_id"] in row.get("runtime_topics",[]):
                continue
            facet=row["proposed_topic_id"]
            tests=[{"phrase":phrase,"topics":recognize(phrase)["topics"]} for phrase in SEASONAL.get(facet,())]
            topic_output.append({"task_id":row["task_id"],"claim_index":row["claim_index"],
                "proposed_topic_id":facet,"runtime_topics":row.get("runtime_topics",[]),
                "registered_keywords":facets.get(facet,{}).get("keywords",[]),"phrase_tests":tests,
                "topic_approved":False,"decision":"HOLD_TOPIC_ROUTING_REVIEW"})
    report={"policy":"SELFQA_RELATED_NAME_AND_ROUTING_REVIEW_ONLY","target_sha":target,
            "handoff_sha256":digest(raw),"facet_review_sha256":digest(review_raw),
            "distinct_names":len(output),"related_occurrences":sum(len(r["links"]) for r in output),
            "variant_trials":sum(len(r["trials"]) for r in output),
            "trial_counts":dict(Counter(t["decision"] for r in output for t in r["trials"])),
            "topic_parent_mismatches":len(topic_output),"related_rows":output,"topic_rows":topic_output,
            "external_calls":0,"verified":0,"published":0,"retested":0,"formal_acceptance":"LOCKED"}
    (root/"selfqa-related-name-review.json").write_bytes(json_bytes(report))
    print("SELFQA_RELATED_NAME_REVIEW "+json.dumps({k:v for k,v in report.items() if k not in ("related_rows","topic_rows")}))

if __name__=="__main__":
    run()
