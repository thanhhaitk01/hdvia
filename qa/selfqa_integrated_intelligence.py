"""One consolidated language/knowledge/learning audit.

Replay only the sealed previous full execution. Restore follow-ups from their
actual parents, preserve scope and execute them through the existing research
orchestrator. No new network calls, no production writes, no recursive retries
without new evidence. Separately capture real answer samples for language review.
"""
import json
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from selfqa_research_queue import digest, require, json_bytes
from selfqa_feedback_loop import offline
from provider_budget import provider_budget

PRIOR_SHA="565e7b29f1dd4d43081ce314620289e1f6dba684"
PRIOR_DIGEST="035bbedfc7fdbd6de83a68d19fa46ad474fe4cce9029a71c10fc10ada4290695"

def load_parent_receipt(raw):
    require(digest(raw)==PRIOR_DIGEST,"Prior execution digest mismatch")
    doc=json.loads(raw)
    require(doc["target_sha"]==PRIOR_SHA and doc["assigned"]==doc["processed"]==
            doc["orchestrator_executed"]==len(doc["cases"])==62
            and doc["followup_questions"]==186
            and doc["verified"]==doc["published"]==doc["score_delta"]==0,
            "Invalid parent receipt")
    require(len({r["case_id"] for r in doc["cases"]})==62,"Duplicate parent case")
    return doc


def restore_tasks(doc):
    from adaptive_research_engine import AdaptiveResearchEngine
    from research_brain import ResearchBrain
    from knowledge_recognition import recognize
    parents={}
    questions=[]
    for row in doc["cases"]:
        require(row["verified"] is False and row["published"] is False,
                "Unexpected parent authority")
        rec=recognize(row["question"])
        entities=rec.get("entities",[])
        require(len(entities)==1 and not rec.get("ambiguities")
                and not rec.get("unresolved_specific")
                and entities[0].get("name")==row["subject"]
                and entities[0].get("entity_id")
                and entities[0].get("recognition_status")!="PENDING_OFFICIAL_RECONCILIATION",
                "Parent identity no longer resolves")
        parent={"question_id":"selfqa:"+row["case_id"],"entity_id":entities[0]["entity_id"],
                "entity":row["subject"],"domain":row["domain"],"question":row["question"],
                "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False}
        task,=ResearchBrain().plan([parent])
        followups=AdaptiveResearchEngine().followups(task,{"status":row["evidence_status"]})
        for item in followups:
            ident=item["question_id"]
            require(ident not in parents,"Duplicate follow-up identity")
            focus=item["question"]
            parents[ident]={"parent":row,"focus":focus}
            # A generic follow-up ('thông tin này') must never lose its referent.
            questions.append({**item,"question":f"Về {row['subject']}, câu hỏi gốc: {row['question']} Yêu cầu kiểm chứng: {focus}",
                              "publication_policy":"REVIEW_REQUIRED",
                              "curator_approved_for_publication":False})
    require(len(questions)==doc["followup_questions"],"Incomplete reconstructed follow-ups")
    plans=ResearchBrain().plan(questions,max_tasks=len(questions))
    require(len(plans)==len(questions),"Planner truncated full assignment")
    return plans,parents


class FollowupCollector:
    """Retained rights metadata is evidence of the metadata fields only.

    Do not reuse it as pixel verification, current operation or latest-image
    proof. Official-source permission holds remain in force.
    """
    def __init__(self,parents):
        self.parents=parents
    def collect(self,task,*,limit=5):
        parent=self.parents[task["question_id"]]
        observations=[]
        if task["domain"]=="MEDIA" and "giấy phép" in parent["focus"]:
            for item in parent["parent"].get("media_candidates",[])[:limit]:
                observations.append({"source":"wikimedia_commons","source_url":item["source_url"],
                                     "entity":task["entity"],"entity_id":task["entity_id"],
                                     "domain":"MEDIA","claim_key":task["question"],"question":task["question"],
                                     "value":{"title":item["filename"],"license":item["license"],
                                              "artist":item["artist"],"file_sha1":item["file_sha1"]},
                                     "confidence":0.55,"attribution":"Retained file metadata only"})
        return {"sources":[],"observations":observations,"execution_ok":bool(observations)}


def run_followups(doc):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from source_registry import public_reference_leads
    from event_reference_leads import event_leads_for_task
    with offline(), TemporaryDirectory(prefix="hdvia-followups-") as tmp:
        plans,parents=restore_tasks(doc)
        orch=IntelligenceOrchestrator(Path(tmp))
        orch.collector=FollowupCollector(parents)
        run=orch.execute_research_cycle({"research":{"tasks":plans}},
                max_tasks=len(plans),generate_followups=False,source_limit=5)
        require(run["executed_tasks"]==len(plans) and run["promoted_claims"]==0
                and run["verified_claims"]==0 and run["followup_questions"]==0,
                "Unexpected execution, recursion or publication")
        by_id={t["task_id"]:t for t in plans}
        rows=[]
        for result in run["collected"]:
            task=by_id[result["task_id"]]
            parent=parents[task["question_id"]]
            observations=result["internet_pipeline"]["fetch"]["observations"]
            evidence=result["internet_pipeline"]["evidence"]
            answer=""
            if observations:
                parts=[]
                for obs in observations:
                    val=obs["value"]
                    parts.append(f"{val['title']}: thông tin giấy phép lưu là {val['license'] or 'chưa rõ'}, tác giả {val['artist'] or 'chưa rõ'}.")
                answer=" ".join(parts)+" Cần kiểm tra lại quyền sử dụng và nội dung ảnh; chưa xác minh trực quan."
            else:
                answer="Chưa có bằng chứng đúng nội dung cần kiểm chứng trong dữ liệu đã giữ."
            rows.append({"question_id":task["question_id"],"parent_case_id":parent["parent"]["case_id"],
                         "subject":task["entity"],"domain":task["domain"],
                         "question":task["question"],"focus":parent["focus"],
                         "research_answer":answer,"evidence_status":evidence["status"],
                         "evidence_count":len(observations),
                         "official_reference_leads":public_reference_leads(task["domain"]),
                         "event_reference_leads":event_leads_for_task(task),
                         "state":"HOLD_METADATA_REVIEW" if observations else "HOLD_EXACT_EVIDENCE",
                         "verified":False,"published":False,"external_calls":0})
        require(len(rows)==len(plans) and len({r["question_id"] for r in rows})==len(plans),
                "Incomplete follow-up report")
        return {"assigned":len(plans),"processed":len(rows),
                "states":dict(Counter(r["state"] for r in rows)),
                "with_evidence":sum(bool(r["evidence_count"]) for r in rows),
                "verified":0,"published":0,"external_calls":0,"cases":rows}


# Not the generated 300-question inventory. Keep actual output and evidence
# metrics, never claim literary quality or factual acceptance from length.
SAMPLES=[
    ("Giới thiệu về Hội An","BALANCED"),
    ("Giới thiệu chi tiết về Huế","DETAILED"),
    ("Cho tôi biết về Đà Nẵng","BALANCED"),
    ("Tìm hiểu về Hạ Long","BALANCED"),
    ("Lịch sử và ẩm thực Huế","SCOPED"),
    ("Nguồn gốc món bún bò Huế","SCOPED"),
    ("Phố cổ Hội An được UNESCO ghi danh Di sản thế giới năm nào?","SCOPED"),
    ("Viết lời thuyết minh về Mỹ Sơn cho học sinh","GUIDE"),
    ("Vì sao Hội An có giá trị văn hóa?","SCOPED"),
    ("Giá vé Đại Nội Huế","OPERATIONAL"),
]

def language_samples():
    from conversation_engine import ConversationIntelligenceEngine
    from language_interaction_engine import LanguageInteractionEngine
    rows=[]
    with offline():
        engine=ConversationIntelligenceEngine()
        language=LanguageInteractionEngine()
        for question,expected in SAMPLES:
            try:
                with provider_budget(2):
                    result=engine.answer(question,allow_inline_research=False)
                answer=str(result.get("answer") or "")
                evidence=result.get("knowledge_evidence") or []
                cognition=result.get("cognition") or {}
                synthesis=cognition.get("synthesis") or {}
                rows.append({"question":question,"expected_style":expected,
                             "language_profile":language.analyze(question)["response_strategy"],
                             "actual_answer":answer,"intent":result.get("intent"),
                             "data_status":result.get("data_status"),
                             "actual_depth":synthesis.get("answer_depth","SCOPED"),
                             "evidence_count":len(evidence),
                             "distinct_facts":len({str(r.get("fact") or "") for r in evidence if r.get("fact")}),
                             "covered_topics":cognition.get("fulfilled"),
                             "requested_topics":cognition.get("total"),
                             "word_count":len(answer.split()),
                             "human_quality_review":"PENDING",
                             "evidence":evidence})
            except Exception as exc:
                rows.append({"question":question,"expected_style":expected,
                             "error_type":type(exc).__name__,"human_quality_review":"PENDING"})
    return rows


def main():
    require(os.getenv("HDVIA_AUTOMATION_STOP","0")=="0","Paused")
    root=Path("qa-results")
    raw=(root/"retained-full-execution"/"selfqa-full-execution.json").read_bytes()
    # Preserve the actual user-facing samples even if the separate follow-up
    # research subsequently encounters a blocked source or runtime error.
    samples=language_samples()
    language_report={"policy":"ACTUAL_CONVERSATION_ENGINE_SAMPLES_V1",
                     "target_sha":os.environ["SELFQA_TARGET_SHA"],
                     "sample_count":len(samples),
                     "sample_errors":sum("error_type" in r for r in samples),
                     "human_quality_review":"PENDING","samples":samples}
    (root/"selfqa-language-samples.json").write_bytes(json_bytes(language_report))
    for row in samples:
        print("SELFQA_LANGUAGE_SAMPLE "+json.dumps(
            {k:v for k,v in row.items() if k not in {"evidence","language_profile"}},
            ensure_ascii=False))
    doc=load_parent_receipt(raw)
    research=run_followups(doc)
    result={"policy":"INTEGRATED_INTELLIGENCE_REVIEW_V1","target_sha":os.environ["SELFQA_TARGET_SHA"],
            "parent_receipt_sha256":digest(raw),"research":research,"language_samples":samples,
            "sample_count":len(samples),"sample_errors":sum("error_type" in r for r in samples),
            "human_quality_review":"PENDING","score_delta":0,"formal_acceptance":"LOCKED"}
    (root/"selfqa-integrated-intelligence.json").write_bytes(json_bytes(result))
    print("SELFQA_INTEGRATED_INTELLIGENCE "+json.dumps({**{k:v for k,v in result.items() if k not in {"research","language_samples"}},
          "research":{k:v for k,v in research.items() if k!="cases"}},ensure_ascii=False))

if __name__=="__main__":
    main()
