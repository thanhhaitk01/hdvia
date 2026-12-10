"""Bounded live smoke of the production research components, isolated QA only.

One real public catalog gap, one initial reference search and at most one
retained-reference read. The initial method is explicitly seeded for this
smoke; no fabricated prior research, no automatic promotion or external AI.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.audit_recognition_knowledge import inventory
from recognition_gap_queue import plan
from research_completion_ledger import ResearchCompletionLedger
from intelligence_orchestrator import IntelligenceOrchestrator
from public_apis import PublicProvider
from research_advisory_bridge import (plan_runtime_gaps,update_runtime_history,
    plan_reference_reads,plan_independent_identity_checks)

def run():
    if os.getenv("GITHUB_ACTIONS")!="true" or os.getenv("HDVIA_QA_LIVE_RESEARCH")!="1":
        raise RuntimeError("Explicit isolated CI opt-in required")
    inv=inventory()
    if inv.get("errors"): raise RuntimeError("Invalid public catalog")
    eligible=[r for r in inv["gaps"] if r.get("kind")=="destination"
              and r.get("province") and r.get("name")
              and "history" in r.get("missing_catalog_fields",[])]
    if not eligible: raise RuntimeError("No eligible public tourism history gap")
    sample={"gaps":[{**eligible[0],"missing_catalog_fields":["history"]}]}
    calls=[]
    real_get=PublicProvider.get
    def bounded_get(provider,path,params,**kw):
        assert len(calls)<2 and provider.name=="wikipedia"
        assert provider.base_url=="https://vi.wikipedia.org" and path=="/w/api.php"
        assert params.get("action")=="query"
        assert kw=={"timeout":8,"max_attempts":1,"follow_redirects":False}
        calls.append({"source":"wikipedia","operation":"SEARCH" if params.get("list")=="search" else "READ"})
        response=real_get(provider,path,params,**kw)
        calls[-1]["http_response_ok"]=response.get("ok") is True
        calls[-1]["attempts"]=response.get("attempts")
        return response
    with tempfile.TemporaryDirectory(prefix="hdvia-live-research-") as tmp:
        root=Path(tmp)
        with patch.dict(os.environ,{"HDVIA_RESEARCH_ADVISORY_SHADOW":"1",
                 "HDVIA_RESEARCH_ALTERNATE_ENABLED":"1",
                 "HDVIA_API_USER_AGENT":"HDVIA-QA/1.0 (https://github.com/thanhhaitk01/hdvia; isolated bounded research)"},clear=True), \
             patch.object(PublicProvider,"get",new=bounded_get), \
             patch("source_research_engine._resolve_coordinates",side_effect=AssertionError("unexpected geocoding")):
            tasks,_,_=plan(root,sample,ResearchCompletionLedger(root),1)
            assert len(tasks)==1
            original=tasks[0]
            def execute(task):
                orch=IntelligenceOrchestrator(root)
                execution=orch.execute_research_cycle({"research":{"tasks":[task]}},max_tasks=1,source_limit=1)
                assert execution["executed_tasks"]==1 and execution["promoted_claims"]==0
                assert execution["verified_claims"]==0
                return plan_runtime_gaps([task],execution)
            search=execute({**original,"research_alternate_source":"wikipedia"})
            history=update_runtime_history({},search)
            # Reload the actual checkpoint; no synthetic reference IDs.
            checkpoint=root/"research-history.json"
            checkpoint.write_text(json.dumps(history,ensure_ascii=False))
            history=json.loads(checkpoint.read_text())
            plan_read=plan_reference_reads([original],history)
            read=None
            if plan_read["rows"]:
                selected=plan_read["rows"][0]
                read=execute({**original,"research_reference_review":{
                    "source_id":selected["source_id"],"reference_id":selected["reference_id"]}})
                history=update_runtime_history(history,read)
                checkpoint.write_text(json.dumps(history,ensure_ascii=False))
                history=json.loads(checkpoint.read_text())
            if read:
                assert search["rows"][0]["reference_ids"][0]==plan_read["rows"][0]["reference_id"]
            independent=plan_independent_identity_checks([original],history)
            assert len(calls)<=2 and all(c["attempts"] in (None,1) for c in calls)
            report={"policy":"LIVE_PUBLIC_REFERENCE_RUNTIME_SMOKE",
                    "task_id":original["task_id"],"entity":original["entity"],
                    "province":original["province"],"initial_method":"QA_SEEDED_REGISTERED_SOURCE",
                    "calls":calls,"search":search,"read":read,
                    "independent_plan":independent,
                    "distinct_methods":history["distinct_methods"],
                    "reference_candidates":len(search["rows"][0]["reference_ids"]),
                    "ranked_reference_ids":search["rows"][0]["reference_ids"],
                    "selected_reference":plan_read["rows"][0]["reference_id"] if plan_read["rows"] else None,
                    "name_match":(read["rows"][0].get("reference_assessment") or {}).get("name_match") if read else None,
                    "locality_mention":(read["rows"][0].get("reference_assessment") or {}).get("locality_mention") if read else None,
                    "ranking_retest":True,
                    "identity_candidates":sum(r["action"]=="REVIEW_IDENTITY_CANDIDATE" for r in (read or {}).get("rows",[])),
                    "reference_reads":sum(c["operation"]=="READ" for c in calls),
                    "external_ai_calls":0,"verified_claims":0,"published_claims":0,
                    "production_writes":0,"production_ready":False}
    out=Path("qa-results/live-runtime-research.json")
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k not in {"search","read","independent_plan"}},ensure_ascii=False))

if __name__=="__main__":
    run()
