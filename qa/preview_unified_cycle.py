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

def review_capacity(prior, sha):
    """Fail before external work if retained review cannot be safely handed off."""
    from qa.unified_learning_handoff import MAX_REVIEW, SCOPE
    if not isinstance(prior, dict):
        raise ValueError("Invalid prior cycle")
    if prior and prior.get("target_sha") != sha:
        raise RuntimeError("Prior cycle requires exact revision reconciliation")
    handoff = prior.get("learning_handoff", {})
    if not isinstance(handoff, dict) or (handoff and handoff.get("target_sha") != sha):
        raise ValueError("Invalid prior review scope")
    identities = handoff.get("review_identities", [])
    if not isinstance(identities, list) or len(identities) > MAX_REVIEW:
        raise ValueError("Invalid retained review backlog")
    seen = set()
    for row in identities:
        if not isinstance(row, dict) or not isinstance(row.get("task_id"), str) or not row["task_id"] or row["task_id"] in seen:
            raise ValueError("Invalid retained review identity")
        if not isinstance(row.get("question"), str) or not row["question"] or len(row["question"]) > 2500:
            raise ValueError("Invalid retained question")
        seen.add(row["task_id"])
    return min(2, MAX_REVIEW - len(identities))


def catalog_cursor(cursor, tasks, result, learning_handoff):
    """Advance only over a contiguous prefix with durable outcome or review receipt."""
    collected = result.get("collected", [])
    if not isinstance(collected, list) or len(collected) != result.get("executed_tasks", 0):
        raise ValueError("Missing execution receipts")
    selected = {task["task_id"] for task in tasks}
    ids = [row.get("task_id") if isinstance(row, dict) else None for row in collected]
    if len(set(ids)) != len(ids) or not set(ids) <= selected:
        raise ValueError("Unknown or duplicate execution receipt")
    pending = {row["task_id"] for row in learning_handoff.get("pending_reviews", [])}
    confirmed = set(ids) | pending
    for task in tasks:
        if task["task_id"] not in confirmed:
            break
        key = task.get("recognition_gap_key")
        if not isinstance(key, str) or not key or len(key) > 200:
            raise ValueError("Invalid catalog key")
        cursor = key
    return cursor


def catalog_batch(orch, tasks):
    """Resume current review rather than collect it again; never authorize held children."""
    ready = [task for task in tasks if orch.completion_ledger.pending_quality_review(task) is None]
    if not ready:
        return {"ok": True, "executed_tasks": 0, "collected": [],
                "verified_claims": 0, "promoted_claims": 0, "durably_queued_followups": 0,
                "next_research_tasks": 0, "next_tasks": []}
    from qa.unified_learning_handoff import MAX_CHILDREN
    return orch.execute_research_cycle({"research":{"tasks":ready}}, max_tasks=len(ready),
                        source_limit=1, followup_task_limit=MAX_CHILDREN)


def confirm_catalog_review_receipts(result, learning_handoff):
    """An attempted read is not sufficient to move the durable cursor."""
    pending={row["task_id"] for row in learning_handoff.get("pending_reviews",[])}
    for row in result.get("collected",[]):
        if not isinstance(row,dict) or row.get("task_id") not in pending:
            raise RuntimeError("Catalog attempt has no durable quality review receipt")


def pending_independent_review(store, checkpoint, sha):
    """Resume the committed handoff before starting more research."""
    if checkpoint is None:
        return None
    from qa.unified_review_feedback import REVIEW_KEY
    review = store.current(REVIEW_KEY)
    reviewed = review["payload"] if review else {}
    if (reviewed.get("target_sha") == sha
            and reviewed.get("handoff_revision") == checkpoint["revision"]):
        return None
    prior = checkpoint["payload"]
    if (prior.get("state") != "CYCLE_REVIEW_REQUIRED"
            or prior.get("target_sha") != sha
            or prior.get("handoff_revision") != checkpoint["revision"]):
        raise RuntimeError("Invalid pending independent review")
    return {**prior, "executed_tasks": 0, "resumed_review": True}


def main():
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    require_scope(os.environ,sha)
    from qa.preview_security_gate import monitored_research, require_clearance
    from qa.preview_governance import claim_execution, require_checkpoint_scope, require_runtime_authorization
    approval = require_runtime_authorization(os.environ, sha)
    require_clearance(os.environ, sha)
    from knowledge_ledger import configured_postgres
    from task_checkpoint_store import configured_task_checkpoints
    from qa.preview_unified_preflight import inspect_worker,require_worker_permissions
    from recognition_gap_queue import plan
    from scripts.audit_recognition_knowledge import inventory
    from intelligence_orchestrator import IntelligenceOrchestrator
    from provider_budget import provider_budget
    root=Path(__file__).resolve().parents[1]
    store=configured_task_checkpoints()
    ledger = configured_postgres()
    permissions = require_worker_permissions(ledger, expected_role=approval.worker_role)
    if not inspect_worker(root,ledger,store,sha)["ledger_preflight_pass"]:
        raise RuntimeError("Shared ledger preflight failed")
    with store.catalog_execution_guard(KEY) as acquired:
        if not acquired:
            print(json.dumps({"state":"BUSY","executed_tasks":0,"publication_authorized":False}))
            return
        require_checkpoint_scope(store, approval)
        checkpoint=store.current(KEY)
        prior=checkpoint["payload"] if checkpoint else {}
        # Validate the old active window, then reconcile its exact independent
        # diagnosis into a separate durable unresolved editorial queue.
        review_capacity(prior,sha)
        pending = pending_independent_review(store, checkpoint, sha)
        if pending is not None:
            print(json.dumps({**pending, **approval.owner_technical_receipt()}, ensure_ascii=False))
            return
        claim_execution(store, approval, stage="collector")
        from qa.editorial_hold_queue import transfer_reviewed_holds
        from research_completion_ledger import ResearchCompletionLedger
        if checkpoint:
            prior,moved=transfer_reviewed_holds(store,ResearchCompletionLedger(root),
                prior,sha=sha,handoff_revision=checkpoint["revision"])
        else:
            moved=0
        capacity=review_capacity(prior,sha)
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
            old_handoff=prior.get("learning_handoff",{})
            editorial_ids=old_handoff.get("editorial_hold_ids",[])
            retained_ids={row["task_id"] for row in old_handoff.get("review_identities",[])}
            retained_ids.update(editorial_ids)
            tasks,_,_=plan(runtime,inv,orch.completion_ledger,capacity,
                           retain_pending_review=True,skip_task_ids=retained_ids)
            tasks=scoped_tasks(tasks)
            if require_runtime_authorization(os.environ, sha) != approval:
                raise RuntimeError("QA collection approval changed")
            require_clearance(os.environ, sha)
            with provider_budget(45), monitored_research(os.environ, sha, deadline=approval.expires_at):
                result=catalog_batch(orch,tasks)
            if result.get("promoted_claims",0) or result.get("verified_claims",0):
                raise RuntimeError("Unexpected candidate publication")
            from qa.unified_learning_handoff import handoff
            from qa.unified_learning_handoff import process_inventory,reconcile_catalog_children
            from vercel_process_routing import ROUTES
            learning_handoff=handoff(tasks,result,store,orch.completion_ledger,
                                     sha=sha,prior=prior.get("learning_handoff"))
            confirm_catalog_review_receipts(result,learning_handoff)
            retained_children=reconcile_catalog_children(store,learning_handoff["review_identities"],
                prior_receipts=prior.get("learning_handoff",{}).get("retained_child_receipts",[]))
            new_ids={r["task_id"] for r in learning_handoff["followup_receipts"]}
            if not new_ids<={r["task_id"] for r in retained_children}:
                raise RuntimeError("New child missing from durable parent inventory")
            learning_handoff["retained_child_receipts"]=retained_children
            learning_handoff["editorial_hold_ids"]=editorial_ids
            learning_handoff["editorial_holds_unresolved"]=len(editorial_ids)
            learning_handoff["total_unresolved_reviews"]=len(editorial_ids)+learning_handoff["unresolved_reviews"]
            selected=catalog_cursor(cursor,tasks,result,learning_handoff)
            report={"state":"CYCLE_REVIEW_REQUIRED","target_sha":sha,"cursor":selected,
                    "selected":len(tasks),"executed_tasks":result.get("executed_tasks",0),
                    "review_capacity_before_execution":capacity,
                    "editorial_holds_transferred":moved,
                    "editorial_holds_unresolved":len(editorial_ids),
                    "backpressure":"WAIT_EDITORIAL_REVIEW" if capacity==0 else "BOUNDED",
                    "held_followups":len(retained_children),
                    "new_held_followups":sum(r["execution_held"] for r in learning_handoff["followup_receipts"]),
                    "evidence_records":result.get("evidence_records_written",0),
                    "retained_followups":result.get("durably_queued_followups",0),
                    "published":0,"external_ai_calls":0,"production_writes":0,
                    "quality_gaps_closed":0,"publication_authorized":False,
                    "handoff_revision":(checkpoint["revision"] if checkpoint else 0)+1,
                    "learning_handoff":learning_handoff,
                    "worker_permissions":permissions,
                    "governance_approval_digest":approval.approval_digest,
                    **approval.owner_technical_receipt(),
                    "process_inventory":process_inventory(ROUTES)}
            if store.append(KEY,report,expected_revision=checkpoint["revision"] if checkpoint else 0)!="COMMITTED":
                raise RuntimeError("Could not confirm cycle checkpoint")
            print(json.dumps(report,ensure_ascii=False))

if __name__=="__main__":
    main()
