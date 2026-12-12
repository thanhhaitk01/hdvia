"""QA-only facet and related-entity review. Recommendations never grant approval."""
import json
import os
from collections import Counter
from pathlib import Path
from selfqa_research_queue import digest, json_bytes, require
from selfqa_feedback_loop import offline

# Explicit reviewer routing hints, not verified claims or resolved identifiers.
HINTS = {
    ("r:740f1a6a30160facdd43",1): ("topic:14/historical_administration", []),
    ("r:7d80ab85e9fbbdb653aa",1): ("topic:09/historical_settlement", ["Alexandre Yersin","cao nguyên Lâm Viên"]),
    ("r:7d80ab85e9fbbdb653aa",2): ("topic:14/historical_administration", ["Duy Tân"]),
    ("r:9cdae2d00bd935d37e24",1): ("topic:03/seasonal_tourism", []),
    ("r:c5265d544de491df1b27",1): ("topic:03/seasonal_tourism", ["Phố cổ Hội An"]),
    ("r:62f28eb6828bafbadc0e",1): ("topic:03/seasonal_tourism", ["Cố đô Huế"]),
    ("r:4867c015a3f67fc9f669",1): ("topic:03/seasonal_tourism", []),
    ("r:70d9f3237bab8055df0e",1): ("topic:03/seasonal_tourism", ["Vịnh Hạ Long"]),
    ("r:e3d9faaaed177eebd7b4",1): ("topic:03/seasonal_tourism", []),
    ("r:1e3d4d117793db705666",1): ("topic:03/seasonal_tourism", []),
    ("r:72bebbd18ff5d390cfbc",1): ("topic:03/seasonal_tourism", ["Lý Sơn"]),
    ("r:72bebbd18ff5d390cfbc",2): ("topic:03/seasonal_tourism", ["Măng Đen","hồ Đăk Ke"]),
    ("r:902f39fe2c308bfba601",1): ("topic:16", ["thành cổ Châu Sa","Ba Tơ"]),
    ("r:902f39fe2c308bfba601",2): ("topic:09/archaeological_cultures", ["Sa Huỳnh","đầm An Khê"]),
    ("r:902f39fe2c308bfba601",3): ("topic:26/regional_food", ["Lý Sơn"]),
    ("r:902f39fe2c308bfba601",4): ("topic:36/site_interpretation", ["Lý Sơn","Thiên Ấn","đầm An Khê"]),
}

def exact_related_candidate(recognized, exact_ids, subject_id):
    """Return a diagnostic candidate only for one exact, distinct identity."""
    entities = recognized.get("entities", [])
    if (recognized.get("status") != "RECOGNIZED" or len(entities) != 1 or
            recognized.get("ambiguities") or recognized.get("unresolved_specific")):
        return None
    entity = entities[0]
    candidate = entity.get("entity_id")
    if (not candidate or candidate == subject_id or set(exact_ids) != {candidate} or
            entity.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return None
    return candidate

def run():
    root = Path("qa-results")
    raw = (root/"selfqa-handoff.json").read_bytes()
    handoff = json.loads(raw)
    identity = json.loads((root/"selfqa-runtime-identity.json").read_bytes())
    imported = json.loads((root/"selfqa-manual-candidate-import.json").read_bytes())
    ledger_raw = (root/"selfqa-manual-candidate-ledger.jsonl").read_bytes()
    fixture_raw = Path("qa/fixtures/selfqa_candidate_review_2026_12_11.json").read_bytes()
    fixture = json.loads(fixture_raw)
    target = os.environ["SELFQA_TARGET_SHA"]
    require(digest(raw)==os.environ["HANDOFF_SHA"]==identity["handoff_sha256"]==imported["handoff_sha256"],"Handoff mismatch")
    require(target==handoff["target_sha"]==handoff["checkout_sha"]==identity["target_sha"]==imported["target_sha"],"Target mismatch")
    require(digest(fixture_raw)==imported["fixture_sha256"],"Fixture mismatch")
    require(imported["verified"]==imported["published"]==imported["retested"]==0,"Unexpected publication")
    rows = [json.loads(line) for line in ledger_raw.splitlines() if line.strip()]
    require(len(rows)==imported["pointer_count"] and len({r["evidence_id"] for r in rows})==len(rows),"Invalid ledger")
    require(all(r["publication_status"]=="NOT_PUBLISHED" and r["evidence_status"]=="CANDIDATE_REVIEW" for r in rows),"Unexpected ledger state")
    plans={p["task_id"]:p for p in handoff["research_plans"]}
    imported_rows={(r["task_id"],r["claim_index"]):r for r in imported["results"]}
    require(set(HINTS)=={(r["task_id"],r["claim_index"]) for r in fixture["claims"]},"Review inventory mismatch")
    output=[]
    covered=set()
    with offline():
        from knowledge_recognition import recognize, taxonomy, deep_facets, build_index, normalize
        index,_=build_index()
        topics={r["id"] for r in taxonomy()}
        facets={r.get("id") or r.get("facet_id"):r["parent_topic_id"] for r in deep_facets()}
        require(len(topics)==40 and len(facets)==266,"Taxonomy inventory changed")
        for claim in fixture["claims"]:
            key=(claim["task_id"],claim["claim_index"])
            prior=imported_rows[key]
            topic, related=HINTS[key]
            require(topic in topics or topic in facets,"Unknown proposed facet")
            parent=facets.get(topic,topic)
            row={"task_id":key[0],"claim_index":key[1],"question_id":claim["question_id"],
                 "subject_entity_id":claim["entity_id_candidate"],"proposed_topic_id":topic,
                 "proposed_parent_topic_id":parent,"topic_approved":False,
                 "related_entity_ids_approved":False,"publication_approved":False,
                 "execution_status":"WAIT_APPROVED_EXECUTOR","status":"HOLD_CURATOR_SCOPE_REVIEW"}
            if prior["status"]!="SANDBOX_CANDIDATE_STORED":
                row["status"]="HOLD_CURRENT_HANDOFF_MISMATCH"
                output.append(row)
                continue
            plan=plans[key[0]]
            require(plan["question_id"]==prior["question_id"]==claim["question_id"],"Task mismatch")
            matching=[r for r in rows if r["entity_id"]==row["subject_entity_id"] and
                      r["question"]==plan["question"] and r["domain"]==plan["domain"] and
                      r["value_excerpt"].get("description")==claim["claim"] and
                      r["value_excerpt"].get("snippet")==claim["scope"]]
            evidence_ids={r["evidence_id"] for r in matching}
            require(len(evidence_ids)==prior["pointers_written"] and not covered.intersection(evidence_ids),"Evidence mapping mismatch")
            covered.update(evidence_ids)
            row["evidence_ids"]=sorted(evidence_ids)
            row["runtime_topics"]=recognize(plan["question"]+" "+claim["claim"])["topics"]
            row["related_entity_review"]=[]
            for label in related:
                recognized=recognize(label)
                entities=[{"entity_id":e.get("entity_id"),"name":e.get("name"),
                           "entity_type":e.get("entity_type"),"recognition_status":e.get("recognition_status")}
                          for e in recognized["entities"]]
                exact_ids=list(index[False].get(normalize(label),{}))
                candidate=exact_related_candidate(recognized,exact_ids,row["subject_entity_id"])
                row["related_entity_review"].append({"label":label,"recognition_status":recognized["status"],
                    "entities":entities,"candidate_id":candidate,"exact_alias_ids":exact_ids,
                    "decision":"REVIEW_MATCH_NOT_APPROVED" if candidate else "HOLD_RELATED_IDENTITY",
                    "relation_approved":False})
            output.append(row)
    require(len(covered)==len(rows),"Unmapped candidate evidence")
    report={"policy":"SELFQA_CANDIDATE_FACET_REVIEW_ONLY","target_sha":target,
            "handoff_sha256":digest(raw),"ledger_sha256":digest(ledger_raw),
            "fixture_sha256":digest(fixture_raw),"counts":dict(Counter(r["status"] for r in output)),
            "related_decisions":dict(Counter(x["decision"] for r in output for x in r.get("related_entity_review",[]))),
            "evidence_mapped":len(covered),"topics_total":len(topics),"facets_total":len(facets),
            "rows":output,"external_calls":0,"verified":0,"published":0,"retested":0,"formal_acceptance":"LOCKED"}
    (root/"selfqa-candidate-facet-review.json").write_bytes(json_bytes(report))
    print("SELFQA_CANDIDATE_FACET_REVIEW "+json.dumps({k:v for k,v in report.items() if k!="rows"}))

if __name__=="__main__":
    run()
