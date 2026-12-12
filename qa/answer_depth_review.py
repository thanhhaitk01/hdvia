"""Independent diagnostic layer over actual answers, not a replacement score.

Repeated answers and short responses are leads for semantic review, not
automatic errors. Use only existing outputs; no network, source promotion,
or claim that length measures factual accuracy.
"""
import hashlib,json
from collections import Counter,defaultdict
from pathlib import Path
import re

def review(rows):
    by_intent=defaultdict(list)
    same=defaultdict(list)
    for row in rows:
        if not isinstance(row,dict):
            continue
        intent=str(row.get("intent") or "UNKNOWN")
        answer=str(row.get("answer") or "").strip()
        question=str(row.get("question") or "")
        state=str(row.get("data_status") or "UNKNOWN")
        entry={"question":question,"intent":intent,"status":state,
               "word_count":len(answer.split()),"evidence_count":row.get("evidence_count",0)}
        by_intent[intent].append(entry)
        if answer and state not in {"UNKNOWN","CANDIDATE"}:
            normalized=" ".join(answer.casefold().split())
            same[hashlib.sha256(normalized.encode()).hexdigest()].append(entry)
    repeated=[{"answer_sha256":key,"questions":items} for key,items in same.items()
              if len({x["question"] for x in items})>1]
    # Broad history requests deserve chronological evidence, not just a
    # generic role in trade. A date token alone does not verify a milestone.
    chronology=[]
    for row in rows:
        if row.get("intent")!="HISTORY":
            continue
        question=str(row.get("question") or "").casefold()
        if "mốc" not in question or "hình thành" not in question:
            continue
        answer=str(row.get("answer") or "")
        years=sorted(set(re.findall(r"\b(?:1[0-9]{3}|20[0-9]{2})\b",answer)))
        chronology.append({"question":row["question"],"status":row.get("data_status"),
                           "year_tokens":years,"word_count":len(answer.split()),
                           "review_flag":"REVIEW_CHRONOLOGY_DEPTH" if len(years)<2 else "REVIEW_SOURCE_AND_SCOPE"})
    return {"policy":"DEPTH_DIAGNOSTICS_ONLY","answers":len(rows),
            "by_intent":{k:{"count":len(v),"status_counts":dict(Counter(x["status"] for x in v)),
                            "short_supported_under_40_words":sum(x["word_count"]<40 and x["status"] not in {"UNKNOWN","CANDIDATE"} for x in v)}
                         for k,v in sorted(by_intent.items())},
            "identical_answer_groups":repeated,"chronology_review":chronology,
            "human_review":"REQUIRED","score_delta":0,"publication_authorized":False}

if __name__=="__main__":
    source=Path("qa-results/selfqa-actual-answers.json")
    data=json.loads(source.read_text(encoding="utf8"))
    out=review(data["answers"])
    out["target_sha"]=data["target_sha"]
    out["source_sha256"]=hashlib.sha256(source.read_bytes()).hexdigest()
    Path("qa-results/selfqa-depth-review.json").write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf8")
    print("SELFQA_DEPTH_REVIEW "+json.dumps({"answers":out["answers"],"identical_answer_groups":len(out["identical_answer_groups"]),"chronology_review":out["chronology_review"],"score_delta":0},ensure_ascii=False))
