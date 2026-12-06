"""Phase 1: read-only structural diagnostics on generated question templates.
This is not independent factual accuracy or end-to-end specialist routing.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from knowledge_recognition import recognize
from knowledge_cognition import plan_query

GROUPS={"cognition","synthesis","guide","complex"}

def base_topic(value):
    return str(value).split("/",1)[0]

def diagnose(queue, recognizer=recognize, planner=plan_query):
    results=[]
    failures=defaultdict(Counter)
    examples={}
    for case in queue:
        group=case["group"]
        if group not in GROUPS: continue
        expected_subjects=set(case["candidate_subject_ids"])
        expected_topics=set(case["candidate_topic_ids"])
        row={"case_id":case["case_id"],"group":group}
        try:
            r=recognizer(case["question"])
            subjects={e["entity_id"] for e in r.get("entities",[])}
            topics={base_topic(t) for t in r.get("topics",[])}
            row.update(recognition_status=r.get("status"),
                       missing_subjects=sorted(expected_subjects-subjects),
                       extra_subjects=sorted(subjects-expected_subjects),
                       missing_topics=sorted(expected_topics-topics),
                       extra_topics=sorted(topics-expected_topics))
            if r.get("status")!="RECOGNIZED":
                outcome="IDENTITY_UNRESOLVED"
            elif subjects!=expected_subjects:
                outcome="SUBJECT_SCOPE_MISMATCH"
            elif group=="cognition":
                outcome="TOPIC_PRESENT" if expected_topics<=topics else "TOPIC_MISSING"
            else:
                # Probe the local typed planner only. Specialist routing must
                # be tested separately; do not force a fake full API response.
                p=planner(case["question"],r,"GUIDE_SCRIPT" if group=="guide" else "HISTORY")
                if not p:
                    outcome="NO_TYPED_PLAN"
                else:
                    observed={(job["entity"]["entity_id"],base_topic(job["facet"])) for job in p.get("jobs",[])}
                    if group=="complex":
                        required=set(zip(case["candidate_subject_ids"],case["candidate_topic_ids"]))
                    else:
                        required={(e,t) for e in expected_subjects for t in expected_topics}
                    row.update(action=p.get("action"),missing_pairs=sorted(required-observed),extra_pairs=sorted(observed-required))
                    if group=="synthesis" and p.get("action")!="COMPARE":
                        outcome="PURPOSE_MISMATCH"
                    elif group=="guide":
                        minutes=re.search(r"(\d+) phút",case["question"])
                        mode="ON_COACH" if "trên xe" in case["question"] else "ON_SITE"
                        if p.get("action")!="GUIDE_SCRIPT" or not minutes or p.get("duration_minutes")!=int(minutes.group(1)) or p.get("guide_mode")!=mode:
                            outcome="GUIDE_CONSTRAINT_MISMATCH"
                        else:
                            outcome="PLAN_MATCH" if observed==required else "PLAN_SCOPE_MISMATCH"
                    else:
                        outcome="PLAN_MATCH" if observed==required else "PLAN_SCOPE_MISMATCH"
            row["diagnostic"]=outcome
        except Exception as exc:
            row.update(diagnostic="ERROR",error_type=type(exc).__name__)
        results.append(row)
        if row["diagnostic"] not in {"TOPIC_PRESENT","PLAN_MATCH"}:
            key="|".join([group,row["diagnostic"],",".join(sorted(expected_topics))])
            failures[key][row.get("recognition_status") or "UNKNOWN"]+=1
            examples.setdefault(key,{"question":case["question"],**row})
    counts=defaultdict(Counter)
    for row in results: counts[row["group"]][row["diagnostic"]]+=1
    return {"scope":"GENERATED_TEMPLATE_STRUCTURAL_DIAGNOSTIC",
            "total":len(results),"groups":{k:dict(v) for k,v in sorted(counts.items())},
            "official_accuracy":None,"independent_reviewed":0,"results":results,
            "failure_breakdown":{k:dict(v) for k,v in sorted(failures.items())},
            "failure_examples":examples,
            "limitations":["Expected IDs/topics derive from question construction, not external gold answers.",
                           "TOPIC_PRESENT allows extra topics; extra matches remain visible per case.",
                           "Typed planner only; no live providers, answer quality, or duration delivery tested.",
                           "No publication or modification of knowledge."]}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--queue",default="beta3-question-review-queue.jsonl")
    p.add_argument("--output",default="beta3-structural-diagnostic.json")
    args=p.parse_args()
    queue=[json.loads(line) for line in Path(args.queue).read_text(encoding="utf-8").splitlines() if line.strip()]
    result=diagnose(queue)
    Path(args.output).write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="results"},ensure_ascii=False,indent=2))
