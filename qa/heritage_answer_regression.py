"""Isolated A/B diagnostic for the newly reviewed heritage batch.

Compare the same exact stable culture questions using the current answer
engine and two seed snapshots. Do not change the formal Self-QA score,
production data, or publication decisions. A difference is a routing or
quality diagnostic, not independent factual certification.
"""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from selfqa_feedback_loop import offline
from qa.knowledge_coverage_diagnostic import FLAGS

def depth_expected_domain(topic_id):
    """Independent expected intent for the exact, single-facet probe.
    Do not derive a passing label from the actual answer's intent.
    Mixed culture questions retain the original CULTURE contract.
    """
    return {"topic:18/customs":"CULTURE","topic:20":"RELIGION","topic:25":"ECONOMY"}[topic_id]


def run():
    import knowledge_layer
    from reviewed_heritage_claims import compile_reviewed_claims,compile_reviewed_depth_claims
    from knowledge_cognition import BY_ID
    from conversation_engine import ConversationIntelligenceEngine
    from self_qa_loop import REPORT_PATH, evaluate_case
    target=os.environ["SELFQA_TARGET_SHA"]
    report=json.loads(REPORT_PATH.read_text(encoding="utf8"))
    if report.get("target_sha")!=target:
        raise ValueError("Mismatched Self-QA report")
    cases=list(dict.fromkeys(r["query"] for r in report["quality_checks"]
                             if r["domain"]=="CULTURE"))
    if not cases or len(cases)>100:
        raise ValueError("Unexpected culture diagnostic scope")
    seed=json.loads(Path(knowledge_layer.TYPED_SEED_FILE).read_text(encoding="utf8"))
    new_ids={r["knowledge_id"] for r in compile_reviewed_claims()}
    if len(new_ids)!=34 or not new_ids<={r["knowledge_id"] for r in seed["records"]}:
        raise ValueError("Incomplete reviewed seed")
    baseline={**seed,"records":[r for r in seed["records"] if r["knowledge_id"] not in new_ids]}
    depth_rows=compile_reviewed_depth_claims()
    depth_ids={r["knowledge_id"] for r in depth_rows}
    if len(depth_ids)!=21 or not depth_ids<={r["knowledge_id"] for r in seed["records"]}:
        raise ValueError("Incomplete reviewed depth seed")
    depth_queries={BY_ID[r["topic_id"]][2][0]+" "+r["entity"]:r for r in depth_rows}
    if len(depth_queries)!=len(depth_rows):
        raise ValueError("Duplicate depth question scope")
    without_depth={**seed,"records":[r for r in seed["records"] if r["knowledge_id"] not in depth_ids]}

    def evaluate(path,queries=cases,tracked_ids=new_ids,expected_domains=None):
        with patch.object(knowledge_layer,"TYPED_SEED_FILE",str(path)):
            engine=ConversationIntelligenceEngine()
            out={}
            for query in queries:
                answer=engine.answer(query,allow_inline_research=False)
                domain=expected_domains[query] if expected_domains is not None else "CULTURE"
                grade=evaluate_case(query,domain,answer)
                used=sorted({cid for e in answer.get("knowledge_evidence",[]) if isinstance(e,dict)
                             for cid in e.get("claim_ids",[]) if isinstance(cid,str)})
                out[query]={"ok":grade["ok"],"failures":grade["failures"],
                            "data_status":answer.get("data_status"),"new_claim_ids":sorted(tracked_ids.intersection(used)),
                            "answer":str(answer.get("answer") or "")[:2000],
                            "intent":answer.get("intent"),
                            "coverage":(answer.get("cognition") or {}).get("coverage",[])}
            return out
    with TemporaryDirectory() as tmp,offline(),patch.dict(os.environ,FLAGS):
        original=Path(tmp)/"without-batch.json"
        current=Path(tmp)/"with-batch.json"
        original.write_text(json.dumps(baseline,ensure_ascii=False),encoding="utf8")
        current.write_text(json.dumps(seed,ensure_ascii=False),encoding="utf8")
        before=evaluate(original)
        after=evaluate(current)
        depth_base=Path(tmp)/"without-depth.json"
        depth_base.write_text(json.dumps(without_depth,ensure_ascii=False),encoding="utf8")
        expected_domains={q:depth_expected_domain(r["topic_id"]) for q,r in depth_queries.items()}
        depth_before=evaluate(depth_base,depth_queries,depth_ids,expected_domains)
        depth_after=evaluate(current,depth_queries,depth_ids,expected_domains)
    depth_results=[{"query":q,"entity_id":r["entity_id"],"topic_id":r["topic_id"],
                    "claim_id":r["knowledge_id"],"expected_domain":expected_domains[q],
                    "before":depth_before[q],"after":depth_after[q],
                    "exact_claim_used":r["knowledge_id"] in depth_after[q]["new_claim_ids"],
                    "quality_gap_closed":False,"publication_authorized":False}
                   for q,r in depth_queries.items()]
    depth_delta={"cases":len(depth_results),
                 "before_pass":sum(r["before"]["ok"] for r in depth_results),
                 "after_pass":sum(r["after"]["ok"] for r in depth_results),
                 "new_passes":sum(not r["before"]["ok"] and r["after"]["ok"] and r["exact_claim_used"] for r in depth_results),
                 "regressions":sum(r["before"]["ok"] and not r["after"]["ok"] for r in depth_results),
                 "exact_claim_consumed":sum(r["exact_claim_used"] for r in depth_results),
                 "remaining_answer_gaps":sum(not r["after"]["ok"] or not r["exact_claim_used"] for r in depth_results)}
    changed=[{"query":q,"without_batch":before[q],"with_batch":after[q]}
             for q in cases if before[q]["ok"]!=after[q]["ok"]]
    result={"policy":"ISOLATED_ANSWER_DELTA_DIAGNOSTIC","target_sha":target,
            "cases":len(cases),"without_batch_pass":sum(x["ok"] for x in before.values()),
            "with_batch_pass":sum(x["ok"] for x in after.values()),
            "new_regressions":sum(before[q]["ok"] and not after[q]["ok"] for q in cases),
            "new_passes":sum(not before[q]["ok"] and after[q]["ok"] for q in cases),
            "new_claims_used_in_cases":sum(bool(x["new_claim_ids"]) for x in after.values()),
            "external_calls":0,"publication_authorized":False,"score_delta":0,
            "changes":changed,"depth_delta":depth_delta}
    artifact=Path("qa-results/heritage-depth-answer-delta.json")
    artifact.parent.mkdir(parents=True,exist_ok=True)
    artifact.write_text(json.dumps({**result,"depth_results":depth_results},ensure_ascii=False,indent=2),encoding="utf8")
    print("HDVIA_HERITAGE_ANSWER_DELTA "+json.dumps(result,ensure_ascii=False))

if __name__=="__main__":
    run()
