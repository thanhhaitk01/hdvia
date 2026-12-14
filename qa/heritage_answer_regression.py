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

def run():
    import knowledge_layer
    from reviewed_heritage_claims import compile_reviewed_claims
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

    def evaluate(path):
        with patch.object(knowledge_layer,"TYPED_SEED_FILE",str(path)):
            engine=ConversationIntelligenceEngine()
            out={}
            for query in cases:
                answer=engine.answer(query,allow_inline_research=False)
                grade=evaluate_case(query,"CULTURE",answer)
                used=sorted({cid for e in answer.get("knowledge_evidence",[]) if isinstance(e,dict)
                             for cid in e.get("claim_ids",[]) if isinstance(cid,str)})
                out[query]={"ok":grade["ok"],"failures":grade["failures"],
                            "data_status":answer.get("data_status"),"new_claim_ids":sorted(new_ids.intersection(used)),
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
    changed=[{"query":q,"without_batch":before[q],"with_batch":after[q]}
             for q in cases if before[q]["ok"]!=after[q]["ok"]]
    result={"policy":"ISOLATED_ANSWER_DELTA_DIAGNOSTIC","target_sha":target,
            "cases":len(cases),"without_batch_pass":sum(x["ok"] for x in before.values()),
            "with_batch_pass":sum(x["ok"] for x in after.values()),
            "new_regressions":sum(before[q]["ok"] and not after[q]["ok"] for q in cases),
            "new_passes":sum(not before[q]["ok"] and after[q]["ok"] for q in cases),
            "new_claims_used_in_cases":sum(bool(x["new_claim_ids"]) for x in after.values()),
            "external_calls":0,"publication_authorized":False,"score_delta":0,
            "changes":changed}
    print("HDVIA_HERITAGE_ANSWER_DELTA "+json.dumps(result,ensure_ascii=False))

if __name__=="__main__":
    run()
