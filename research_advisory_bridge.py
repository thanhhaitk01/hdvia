"""Bridge research checkpoints to grouped, governed advisory requests.

Pure planning: no network, credentials, user prompts, knowledge writes or rollout.
A runtime worker must separately authorize and execute an advisory request.
"""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import argparse
import hashlib
import json
import re

from hdvia_advisory_learning import route
from hdvia_free_advisory_gateway import PROVIDERS, POLICY_VERSION, authorization
from hdvia_automation_control import digest, require

ACTIONS = {
    "RESOLVE_NAME_TYPE_AND_LOCALITY": "IDENTITY_RESEARCH",
    "FIND_OFFICIAL_DATED_IDENTITY_EVIDENCE": "AUTHORITATIVE_SOURCE",
    "CHECK_INDEPENDENT_SCOPED_IDENTITY": "AUTHORITATIVE_SOURCE",
    "ASSESS_DOCUMENT_ACCESS_AND_CLAIM_RELEVANCE": "DOCUMENT_REVIEW",
    "CHECK_ACCESS_TERMS_AND_CLAIM_SCOPE": "DOCUMENT_REVIEW",
    "FIND_DIFFERENT_APPROVED_PROVIDER": "GEMINI_METHOD",
    "REPLAN_SEARCH_QUERY_OR_PROVIDER": "GEMINI_METHOD",
    "RESUME_SCHOLARLY_METADATA_DISCOVERY": "BOUNDED_SOURCE_RESEARCH",
}

def plan(checkpoint, *, now=None):
    require(isinstance(checkpoint, dict) and checkpoint.get("schema_version") == 1
            and checkpoint.get("policy") == "QA_CONTINUATION_HISTORY_ONLY"
            and type(checkpoint.get("verified_claims")) is int
            and checkpoint["verified_claims"] == 0
            and type(checkpoint.get("published")) is int
            and checkpoint["published"] == 0, "unsafe checkpoint")
    rows = checkpoint.get("rows")
    require(isinstance(rows, list) and len(rows) <= 12, "invalid research batch")
    routed, blocked, ids = [], [], set()
    for row in rows:
        require(isinstance(row, dict), "invalid task")
        wid = row.get("work_id")
        require(isinstance(wid, str) and re.fullmatch(r"handoff:[0-9a-f]{24}", wid)
                and wid not in ids, "duplicate or invalid work identity")
        ids.add(wid)
        require(all(row.get(k) is False for k in
                    ("identity_verified", "claim_verified", "publication_authorized")),
                "unexpected verification or publication state")
        action = row.get("next_action")
        require(isinstance(action, str) and action in ACTIONS, "unsupported action")
        history = row.get("history")
        require(isinstance(history, list) and len(history) <= 2
                and all(isinstance(h,dict) and isinstance(h.get("strategy"),str)
                        and isinstance(h.get("metadata_leads"),list)
                        and len(h["metadata_leads"])<=3
                        and all(isinstance(m,dict) and m.get("claim_verified") is False
                                for m in h["metadata_leads"]) for h in history),
                "invalid history")
        strategies = {h["strategy"] for h in history}
        require(len(strategies)==len(history) and strategies <=
                {"CROSSREF_BIBLIOGRAPHIC","CROSSREF_TITLE_ONLY"}, "invalid strategies")
        lane=ACTIONS[action]
        # The generic Gemini prompt is appropriate only when both bounded
        # search methods were attempted and no name-matched metadata exists.
        if lane == "GEMINI_METHOD":
            if strategies != {"CROSSREF_BIBLIOGRAPHIC","CROSSREF_TITLE_ONLY"} or any(
                    m.get("entity_title_mention") is True for h in history for m in h["metadata_leads"]):
                lane="REVIEW_BEFORE_ADVISORY"
            else:
                blocked.append(wid)
        routed.append({"work_id":wid,"action":action,"lane":lane,
                       "publication_authorized":False,"claim_verified":False})
    requests=[]
    if blocked:
        method="PUBLIC_SOURCE_METHOD"
        decision=route("NO_PUBLIC_LEAD")
        require(decision["channel"]=="GEMINI" and decision["advice_is_evidence"] is False,
                "advisory policy mismatch")
        # Same ID as consult(), so repeated batches cannot spend a new
        # provider call on the identical fixed method.
        requests.append({"request_id":digest([POLICY_VERSION,"gemini",method]),
                         "provider":"gemini","model":PROVIDERS["gemini"]["model"],
                         "method":method,"work_ids":sorted(blocked),
                         "authorization_status":authorization("gemini", now or datetime.now(timezone.utc)),
                         "state":"WAITING_AUTHORIZED_DURABLE_EXECUTOR",
                         "advice_is_evidence":False,"publication_authorized":False})
    return {"policy":"RESEARCH_ADVISORY_PLAN_ONLY","tasks":len(rows),
            "lanes":dict(Counter(r["lane"] for r in routed)),
            "routes":sorted(routed,key=lambda r:r["work_id"]),
            "requests":requests,"external_ai_calls":0,
            "verified_claims":0,"published":0,"automatic_rollout":False}

def self_test():
    import os
    from unittest.mock import patch
    def row(i, action, history=None):
        return {"work_id":"handoff:"+format(i,"024x"),"next_action":action,
                "history":history or [],"identity_verified":False,
                "claim_verified":False,"publication_authorized":False}
    def history(relevant=False):
        return [{"strategy":s,"metadata_leads":[{"entity_title_mention":relevant,
                    "claim_verified":False}]} for s in ("CROSSREF_BIBLIOGRAPHIC","CROSSREF_TITLE_ONLY")]
    state={"schema_version":1,"policy":"QA_CONTINUATION_HISTORY_ONLY",
           "verified_claims":0,"published":0,"rows":[
                row(1,"FIND_DIFFERENT_APPROVED_PROVIDER",history()),
                row(2,"REPLAN_SEARCH_QUERY_OR_PROVIDER",history()),
                row(3,"CHECK_ACCESS_TERMS_AND_CLAIM_SCOPE"),
                row(4,"CHECK_INDEPENDENT_SCOPED_IDENTITY"),
                row(5,"FIND_DIFFERENT_APPROVED_PROVIDER",history(True))]}
    with patch.dict(os.environ,{},clear=True):
        a=plan(state)
        assert len(a["requests"])==1 and len(a["requests"][0]["work_ids"])==2
        assert a["requests"][0]["authorization_status"]=="DISABLED"
        assert a["lanes"]["REVIEW_BEFORE_ADVISORY"]==1
        assert a["lanes"]["DOCUMENT_REVIEW"]==1 and a["lanes"]["AUTHORITATIVE_SOURCE"]==1
        assert a["external_ai_calls"]==a["verified_claims"]==a["published"]==0
        assert plan({**state,"rows":list(reversed(state["rows"]))})==a
        for invalid in ({**state,"published":1},
                        {**state,"rows":[state["rows"][0]]*2},
                        {**state,"rows":[{**state["rows"][0],"claim_verified":True}]},
                        {**state,"rows":[row(6,"UNRECOGNIZED")]}):
            try: plan(invalid)
            except ValueError: pass
            else: raise AssertionError("unsafe state accepted")
    print("Research advisory planning contract: PASS")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--checkpoint",type=Path)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    if args.self_test:
        self_test()
        return
    require(args.checkpoint is not None and args.output is not None
            and args.checkpoint.resolve()!=args.output.resolve(),"distinct input and output required")
    require(args.checkpoint.stat().st_size<=1048576,"checkpoint size")
    raw=args.checkpoint.read_bytes()
    out=plan(json.loads(raw))
    out["checkpoint_sha256"]=hashlib.sha256(raw).hexdigest()
    args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in out.items() if k not in {"routes","requests"}},ensure_ascii=False))

if __name__=="__main__":
    main()
