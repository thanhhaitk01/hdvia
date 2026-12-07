"""Phase 1: deterministic, bounded real-engine answer sampling and gap handoff.
No official accuracy without approved independent reference reviews.
"""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from conversation_engine import ConversationIntelligenceEngine

def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]

def gap_handoff(report):
    gaps=defaultdict(list)
    for row in report["results"]:
        if row["diagnostic"] not in {"TYPED_EVIDENCE_PRESENT","GAP_POLICY_MATCH"}:
            gaps[(row["group"],row["entity_id"],row["topic_id"],row["diagnostic"])].append(row["case_id"])
    rows=[{"group":g,"entity_id":e,"topic_id":t,"finding":d,"case_ids":sorted(ids),
           "status":"NEEDS_REVIEW","target_phase":2 if g=="knowledge" else 4}
          for (g,e,t,d),ids in sorted(gaps.items())]
    return {"scope":"DEDUPLICATED_DIAGNOSTIC_HANDOFF","unique_gaps":len(rows),
            "by_group":dict(Counter(r["group"] for r in rows)),"records":rows,
            "published":False}

def sample_answers(queue,per_group=100,engine=None):
    if not 1<=per_group<=2000: raise ValueError("bounded sample size")
    groups=defaultdict(list)
    for case in queue:
        # Self-learning questions require actual learning scenarios, not chat.
        if case["group"]!="learning": groups[case["group"]].append(case)
    samples=[]
    for group,rows in sorted(groups.items()):
        samples.extend(sorted(rows,key=lambda r:hashlib.sha256(r["case_id"].encode()).hexdigest())[:per_group])
    results=[];counts=defaultdict(Counter);scope_flags=defaultdict(Counter)
    disabled={k:"0" for k in ("HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH","HDVIA_AI_AUTO_ENRICH")}
    def no_network(*a,**k): raise OSError("QA offline network disabled")
    with patch.dict(os.environ,disabled),patch("socket.socket.connect",no_network),patch("socket.socket.connect_ex",no_network),patch("socket.getaddrinfo",no_network):
        engine=engine or ConversationIntelligenceEngine()
        for case in samples:
            row={"case_id":case["case_id"],"group":case["group"],"question":case["question"]}
            try:
                result=engine.answer(case["question"])
                answer=str(result.get("answer") or "").strip()
                status=str(result.get("data_status") or "UNSPECIFIED")
                if not result.get("ok") or not answer: status="EMPTY_OR_FAILED"
                sources=result.get("sources") or []
                evidence=result.get("knowledge_evidence") or []
                expected=set(case.get("candidate_topic_ids") or [])
                flag="REVIEW_REQUIRED"
                if (status=="VERIFIED" and expected and expected.isdisjoint({"topic:01","topic:14"})
                        and sources==["Vietnam Province Catalog 2025"] and not evidence):
                    flag="ADMIN_REFERENCE_WITHOUT_REQUESTED_TOPIC_EVIDENCE"
                row.update(answer=answer,data_status=status,source_count=len(sources),
                           evidence_count=len(evidence),expected_topics=sorted(expected),scope_diagnostic=flag)
                scope_flags[case["group"]][flag]+=1
            except Exception as exc:
                status="ERROR";row.update(data_status=status,error_type=type(exc).__name__)
            counts[case["group"]][status]+=1;results.append(row)
    return {"scope":"ALL_NON_LEARNING_OFFLINE_ENGINE_ANSWERS_UNSCORED" if len(results)==sum(len(v) for v in groups.values()) else "ACTUAL_OFFLINE_ENGINE_ANSWERS_UNSCORED","sampled":len(results),
            "scope_flags":{g:dict(c) for g,c in scope_flags.items()},
            "groups":{g:dict(c) for g,c in counts.items()},"results":results,
            "accuracy":None,"independent_reviewed":0,
            "limitations":["Actual conversation answers exclude learning scenarios, which require separate simulation.",
                           "Data status is a self-reported engine label, not fact checking.",
                           "Network disabled; no live HTTP, provider availability or actual self-learning."]}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--queue",default="beta3-question-review-queue.jsonl")
    p.add_argument("--diagnostic",default="beta3-evidence-learning-diagnostic.json")
    p.add_argument("--per-group",type=int,default=100)
    a=p.parse_args()
    gaps=gap_handoff(json.loads(Path(a.diagnostic).read_text(encoding="utf-8")))
    answers=sample_answers(read_jsonl(a.queue),a.per_group)
    for name,report,omit in [("beta3-phase1-gap-handoff.json",gaps,"records"),("beta3-phase1-answer-sample.json",answers,"results")]:
        Path(name).write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print(json.dumps({k:v for k,v in report.items() if k!=omit},ensure_ascii=False,indent=2))
