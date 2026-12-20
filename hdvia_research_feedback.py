"""Candidate-only feedback adapter using existing HDVIA engines.

An unresolved review produces scoped follow-up plans, never a verified claim.
No provider calls, real account data, warehouse writes or automatic publication.
The plans are durable outputs of the existing control ledger; executing a
future acquisition task still requires an authorized, budgeted connector.
"""
from __future__ import annotations
import math
import re
from knowledge_gap_engine import KnowledgeGapEngine
from adaptive_research_engine import AdaptiveResearchEngine
from research_result_evaluator import ResearchResultEvaluator
from research_brain import ResearchBrain
from learning_priority_engine import LearningPriorityEngine

COMMON={"publication_authorized":False,"verified_facts":0,"external_ai_calls":0,"production_write":False}
DOMAINS={"GEOGRAPHY","HISTORY","CULTURE","FOOD","TOURISM","GENERAL"}
def require(ok,msg):
    if not ok:raise ValueError(msg)

def scoped_input(q,t,data):
    cid=q["cell_id"]
    require(re.fullmatch(r"adm:\d{2}:topic:(0[1-9]|[1-3]\d|40)",cid),"bad cell")
    for k in ("province","topic"):
        require(isinstance(q.get(k),str) and 0<len(q[k])<=200 and q[k]==t.get(k),"bad scope")
    domain=q.get("domain","GENERAL")
    require(domain in DOMAINS,"unsupported domain")
    return {**data,"province":q["province"],"topic":q["topic"],"domain":domain}

def build_feedback(data):
    require(data.get("original_claim_supplied") is False,"claim scope unavailable")
    cid,province,topic,domain=(data[k] for k in ("cell_id","province","topic","domain"))
    require(isinstance(cid,str) and re.fullmatch(r"adm:\d{2}:topic:(0[1-9]|[1-3]\d|40)",cid),"bad cell")
    entity_id, topic_number=cid.rsplit(":topic:",1)
    topic_id="topic:"+topic_number
    task={"task_id":data["research_task_id"],"entity_id":entity_id,"topic_id":topic_id,
          "entity":province,"domain":domain,
          "review_only":True,"execution_authorized":False,"source_read_authorized":False,
          "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False,
          "question":f"{province} — {topic}: đối chiếu dữ kiện gốc và phạm vi hành chính."}
    gap=KnowledgeGapEngine().detect(task["question"],place=province,domain=domain,sources=[],coverage=0.0)
    require(bool(gap.get("gaps")),"expected unresolved gap")
    evidence={"status":"UNVERIFIED"}
    # For national security topic, restrict the next action to civil travel safety.
    followups=AdaptiveResearchEngine().followups(task,evidence,max_questions=2) if not cid.endswith(":34") else [
        {"question":"Có khuyến cáo an toàn du lịch dân sự công khai nào cần kiểm chứng không?"}]
    evaluation=ResearchResultEvaluator().evaluate(task,evidence,followups)
    require(evaluation["decision"]=="RESEARCH_AGAIN","unresolved task cannot be completed")
    questions=[]
    for i,f in enumerate(followups):
        scope="An toàn du lịch dân sự" if cid.endswith(":34") else topic
        questions.append({"question_id":f"phase2:feedback:{cid}:{i+1}","entity_id":entity_id,
            "topic_id":topic_id,"entity":province,"parent_task_id":task["task_id"],
            "parent_question_id":"phase2:"+cid,"review_only":True,
            "execution_authorized":False,"source_read_authorized":False,
            "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False,
            "domain":domain,"question":f"{province} — {scope}: {f['question']}","status":"OPEN"})
    plans=ResearchBrain().plan(questions,max_tasks=2)
    ranked=LearningPriorityEngine().rank([{**p,"gap_severity":gap["gaps"][0]["severity"],
        "freshness_need":.4,"geo_relevance":1.0,"risk":.3,"source_availability":.5} for p in plans])
    safe_plans=[{"task_id":p["task_id"],"cell_id":cid,"question":p["question"],"domain":p["domain"],
        "entity_id":p["entity_id"],"topic_id":p["topic_id"],"parent_task_id":p["parent_task_id"],
        "question_id":p["question_id"],"review_only":p["review_only"],
        "execution_authorized":p["execution_authorized"],"source_read_authorized":p["source_read_authorized"],
        "publication_authorized":False,"priority":p["score"],
        "state":"WAITING_AUTHORIZED_SOURCE_AND_ORIGINAL_CLAIM"} for p in ranked]
    return validate_feedback({**COMMON,"outcome":"RESEARCH_AGAIN","cell_id":cid,
        "parent_task_id":task["task_id"],"followup_plans":safe_plans,"original_claim_required":True})

def validate_feedback(result):
    require(isinstance(result,dict) and set(result)==set(COMMON)|{"outcome","cell_id","parent_task_id","followup_plans","original_claim_required"},"bad feedback shape")
    require(all(type(result.get(k)) is type(v) and result[k]==v for k,v in COMMON.items()),"unsafe feedback")
    require(result["outcome"]=="RESEARCH_AGAIN" and result["original_claim_required"] is True,"invalid feedback decision")
    cid=result["cell_id"]
    require(isinstance(cid,str) and re.fullmatch(r"adm:\d{2}:topic:(0[1-9]|[1-3]\d|40)",cid),"bad feedback cell")
    require(isinstance(result["parent_task_id"],str) and bool(result["parent_task_id"]),"missing parent")
    plans=result["followup_plans"]
    require(isinstance(plans,list) and 1<=len(plans)<=2,"unbounded feedback")
    ids=set()
    for p in plans:
        require(isinstance(p,dict) and set(p)=={"task_id","cell_id","question","domain","priority","state",
                "entity_id","topic_id","parent_task_id","question_id","review_only",
                "execution_authorized","source_read_authorized","publication_authorized"},"bad plan")
        eid,number=cid.rsplit(":topic:",1)
        require(p["entity_id"]==eid and p["topic_id"]=="topic:"+number
                and p["parent_task_id"]==result["parent_task_id"]
                and p["question_id"] in {f"phase2:feedback:{cid}:1",f"phase2:feedback:{cid}:2"},
                "feedback scope/lineage mismatch")
        from research_brain import task_identity
        require(p["task_id"]==task_identity(p),"feedback task identity mismatch")
        require(p["review_only"] is True and p["execution_authorized"] is False
                and p["source_read_authorized"] is False and p["publication_authorized"] is False,
                "feedback authority escalation")
        require(p["cell_id"]==cid and p["domain"] in DOMAINS and p["state"]=="WAITING_AUTHORIZED_SOURCE_AND_ORIGINAL_CLAIM","invalid followup scope")
        require(isinstance(p["task_id"],str) and re.fullmatch(r"r:[0-9a-f]{20}",p["task_id"]) and p["task_id"] not in ids,"bad followup identity")
        require(isinstance(p["question"],str) and 0<len(p["question"])<=1000,"bad question")
        require(type(p["priority"]) in (float,int) and math.isfinite(p["priority"]) and 0<=p["priority"]<=1,"invalid priority")
        ids.add(p["task_id"])
    return result
