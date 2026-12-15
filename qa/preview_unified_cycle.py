"""One bounded candidate-only research cycle on the durable Preview QA store.

Uses existing production research components. No paid AI, production writes,
public claim promotion, automatic scheduling or assertion of full acceptance.
"""
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

KEY="unified-preview:catalog-rotation"
BRANCH="refs/heads/qa/issue-59-release-gate"

def require_scope(env, sha):
    if (not re.fullmatch(r"[0-9a-f]{40}",sha) or env.get("HDVIA_UNIFIED_PREVIEW_SHA")!=sha
        or env.get("GITHUB_SHA")!=sha or env.get("GITHUB_ACTIONS")!="true"
        or env.get("GITHUB_REPOSITORY")!="thanhhaitk01/hdvia"
        or env.get("GITHUB_EVENT_NAME")!="workflow_dispatch" or env.get("GITHUB_REF")!=BRANCH
        or env.get("VERCEL_ENV")!="qa" or env.get("HDVIA_AUTOMATION_STOP","0")!="0"
        or env.get("HDVIA_KNOWLEDGE_LEDGER_BACKEND")!="postgres"
        or env.get("HDVIA_TASK_CHECKPOINT_BACKEND")!="postgres"):
        raise RuntimeError("Explicit exact-revision isolated Preview approval required")

def scoped_tasks(tasks):
    from source_registry import free_reference_access
    if free_reference_access("wikipedia")!="FREE_REFERENCE_CANDIDATE":
        raise RuntimeError("Reference source not approved")
    return [{**task,"review_lane":True,"review_source_allowlist":["wikipedia"],
             "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False,
             "publication_authorized":False,"research_alternate_source":"wikipedia"}
            for task in tasks[:2]]

def main():
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    require_scope(os.environ,sha)
    from knowledge_ledger import configured_postgres
    from task_checkpoint_store import configured_task_checkpoints
    from qa.preview_unified_preflight import inspect
    from recognition_gap_queue import plan
    from scripts.audit_recognition_knowledge import inventory
    from intelligence_orchestrator import IntelligenceOrchestrator
    from provider_budget import provider_budget
    root=Path(__file__).resolve().parents[1]
    if not inspect(root,configured_postgres())["ledger_preflight_pass"]:
        raise RuntimeError("Shared ledger preflight failed")
    store=configured_task_checkpoints()
    with store.catalog_execution_guard(KEY) as acquired:
        if not acquired:
            print(json.dumps({"state":"BUSY","executed_tasks":0,"publication_authorized":False}))
            return
        checkpoint=store.current(KEY)
        prior=checkpoint["payload"] if checkpoint else {}
        cursor=prior.get("cursor","")
        if not isinstance(cursor,str) or len(cursor)>200:
            raise ValueError("Invalid retained cursor")
        inv=inventory()
        if inv.get("errors"):
            raise RuntimeError("Catalog inventory invalid")
        with tempfile.TemporaryDirectory(prefix="hdvia-preview-worker-") as tmp:
            runtime=Path(tmp)
            state=runtime/"data/acquisition/recognition_gap_queue.json"
            state.parent.mkdir(parents=True)
            state.write_text(json.dumps({"cursor":cursor,"entries":{}}),encoding="utf8")
            orch=IntelligenceOrchestrator(root,runtime_root=runtime)
            tasks,_,_=plan(runtime,inv,orch.completion_ledger,2)
            tasks=scoped_tasks(tasks)
            with provider_budget(45):
                result=orch.execute_research_cycle({"research":{"tasks":tasks}},
                          max_tasks=2,source_limit=1,followup_task_limit=2) if tasks else {}
            if result.get("promoted_claims",0) or result.get("verified_claims",0):
                raise RuntimeError("Unexpected candidate publication")
            from qa.unified_learning_handoff import handoff
            from qa.unified_learning_handoff import process_inventory
            from vercel_process_routing import ROUTES
            learning_handoff=handoff(tasks,result,store,orch.completion_ledger,
                                     sha=sha,prior=prior.get("learning_handoff"))
            selected=tasks[-1]["recognition_gap_key"] if tasks else cursor
            report={"state":"CYCLE_REVIEW_REQUIRED","target_sha":sha,"cursor":selected,
                    "selected":len(tasks),"executed_tasks":result.get("executed_tasks",0),
                    "evidence_records":result.get("evidence_records_written",0),
                    "retained_followups":result.get("durably_queued_followups",0),
                    "published":0,"external_ai_calls":0,"production_writes":0,
                    "quality_gaps_closed":0,"publication_authorized":False,
                    "handoff_revision":(checkpoint["revision"] if checkpoint else 0)+1,
                    "learning_handoff":learning_handoff,
                    "process_inventory":process_inventory(ROUTES)}
            if store.append(KEY,report,expected_revision=checkpoint["revision"] if checkpoint else 0)!="COMMITTED":
                raise RuntimeError("Could not confirm cycle checkpoint")
            print(json.dumps(report,ensure_ascii=False))

if __name__=="__main__":
    main()
