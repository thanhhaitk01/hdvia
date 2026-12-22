"""Read an approved snapshot from stdin. Do not persist prompts, secrets or answers."""
import json
import os
import sys
from unittest.mock import patch
from knowledge_claims import has_public_evidence
from knowledge_ledger import PostgresKnowledgeLedger
from selfqa_feedback_loop import offline
from conversation_engine import ConversationIntelligenceEngine
from learning_recheck import traceable


def run(rows, claim_id):
    if os.environ.get("HDVIA_AUTOMATION_STOP") != "0":
        raise SystemExit("STOP")
    records = [PostgresKnowledgeLedger._record((r["claim_id"], int(r["revision"]), r["payload"]))
               for r in rows]
    targets = [x for x in records if x["knowledge_id"] == claim_id]
    if len(targets) != 1 or not has_public_evidence(targets[0]):
        return {"state": "HOLD"}
    x = targets[0]
    q = x.get("question", "")
    if not q.startswith("Giới thiệu về ") or not x.get("origin_candidate_ids"):
        return {"state": "REVIEW_FORMAT"}
    title = q[len("Giới thiệu về "):].strip(" .?!")
    if not title:
        return {"state": "HOLD"}
    questions = [q, "Kể về " + title, "Cho tôi biết về " + title + "?"]
    with offline(), patch.dict(os.environ, VERCEL_ENV="production", HDVIA_PRODUCTION_LEDGER_READ="1"), patch(
            "production_knowledge_reader.production_snapshot", return_value=tuple(map(json.dumps, records))):
        engine = ConversationIntelligenceEngine()
        results = [engine.answer(s, allow_inline_research=False) for s in questions]
        negative = engine.answer("Giá vé " + title + " hôm nay?", allow_inline_research=False)
    hits = [traceable(r, x) for r in results]
    leak = x["value"] in negative.get("answer","") or any(
        claim_id in item.get("claim_ids", []) for item in negative.get("knowledge_evidence", []))
    return {"state": "TRACE_OK" if all(hits) and not leak else "RECHECK_FAILED",
            "revision": x["revision"], "hits": hits, "wrong_price_evidence": leak}


if __name__ == "__main__":
    print(json.dumps(run(json.load(sys.stdin), sys.argv[1])))
