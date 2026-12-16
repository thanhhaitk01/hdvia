"""Bounded shared research coordination on disposable 1.0 CI only.

The actual orchestrator selects durable tasks and rechecks their retained
revision, rights, cooldown and per-task database lock. This entry point
adds a same-database cycle guard. It cannot grant a source permission or
enable a production/online worker.
"""
import os
import re
import subprocess
from pathlib import Path

CYCLE_KEY="foundation:retained-research-cycle"
RECEIPT_KEY="foundation:retained-research-receipt"
ROOT=Path(__file__).resolve().parents[1]

def require_scope(env):
    from psycopg.conninfo import conninfo_to_dict
    if (env.get("GITHUB_REF")!="refs/heads/1.0"
            or env.get("GITHUB_ACTIONS")!="true"
            or env.get("GITHUB_EVENT_NAME")!="push"
            or env.get("GITHUB_REPOSITORY")!="thanhhaitk01/hdvia"
            or env.get("VERCEL_ENV")!="qa"
            or env.get("HDVIA_KNOWLEDGE_LEDGER_BACKEND")!="postgres"
            or env.get("HDVIA_TASK_CHECKPOINT_BACKEND")!="postgres"
            or any(env.get(k) for k in ("VERCEL","DATABASE_URL","POSTGRES_URL",
                "NEON_DATABASE_URL","NEON_POSTGRES_URL","NEON_DATABASE_URL_UNPOOLED",
                "POSTGRES_PRISMA_URL","SUPABASE_DB_URL","HDVIA_PREVIEW_DATABASE_URL"))):
        raise RuntimeError("Isolated clean-branch research scope required")
    sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    if not re.fullmatch(r"[0-9a-f]{40}",sha) or env.get("GITHUB_SHA")!=sha:
        raise RuntimeError("Exact clean-branch checkout required")
    cfg=conninfo_to_dict(env.get("HDVIA_QA_KNOWLEDGE_DATABASE_URL",""))
    if (cfg.get("host")!="127.0.0.1" or cfg.get("user")!="hdvia_test"
            or not re.fullmatch(r"hdvia_qa_[0-9a-f]{32}",cfg.get("dbname",""))
            or cfg.get("hostaddr") or cfg.get("service")):
        raise RuntimeError("Disposable CI database required")
    return cfg

def shared_store(orch):
    """Reject an injected store bound to a different database."""
    from psycopg.conninfo import conninfo_to_dict
    from task_checkpoint_store import PostgresTaskCheckpoints
    cfg=require_scope(os.environ)
    shared=getattr(orch.memory,"_shared",None)
    completion=getattr(orch.completion_ledger,"_shared",None)
    if any(not isinstance(s,PostgresTaskCheckpoints)
           or conninfo_to_dict(s._ledger._dsn)!=cfg for s in (shared,completion)):
        raise RuntimeError("Exact shared checkpoint store required")
    return shared

def inspect_batch(orch):
    """Read-only receipt reconciliation; never grant authority or clear a hold."""
    shared=shared_store(orch)
    row=shared.current(RECEIPT_KEY)
    def report(state,revision=0,confirmed=0):
        return {"state":state,"revision":revision,"confirmed_completions":confirmed,
                "independent_monitor_verified":False,"runtime_accepted":False,
                "release_authorized":False,"execution_authorized":False}
    if row is None:
        return report("NO_BATCH_RECEIPT")
    data=row["payload"]
    rev=row["revision"]
    if data.get("target_sha")!=os.environ.get("GITHUB_SHA"):
        return report("HOLD_RECEIPT_REVISION_MISMATCH",rev)
    selected=data.get("selected")
    if (not isinstance(selected,list) or not 1<=len(selected)<=4
            or not all(isinstance(t,str) and 0<len(t)<=200 for t in selected)
            or len(set(selected))!=len(selected)
            or data.get("publication_authorized") is not False):
        return report("HOLD_INVALID_BATCH_RECEIPT",rev)
    if data.get("state")=="STARTED":
        return report("HOLD_INTERRUPTED_BATCH_REVIEW",rev)
    completed=data.get("completions")
    if (data.get("state")!="REVIEW_REQUIRED" or not isinstance(completed,list)
            or len(completed)>len(selected)):
        return report("HOLD_INVALID_BATCH_RECEIPT",rev)
    seen=set()
    for item in completed:
        if (not isinstance(item,dict) or set(item)!={"task_id","completion_id","record_id"}
                or any(not isinstance(v,str) or not v for v in item.values())
                or item["task_id"] not in selected or item["task_id"] in seen
                or not re.fullmatch(r"rc:[0-9a-f]{24}",item["completion_id"])
                or not re.fullmatch(r"rcr:[0-9a-f]{24}",item["record_id"])):
            return report("HOLD_INVALID_BATCH_RECEIPT",rev)
        seen.add(item["task_id"])
        current=shared.current("completion:"+item["completion_id"])
        if current is None or any(current["payload"].get(k)!=v for k,v in item.items()):
            return report("HOLD_COMPLETION_RECEIPT_CHANGED",rev)
    return report("BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED",rev,len(seen))

def run_batch(orch, *, limit=2, source_limit=1):
    from research_task_admission import research_stopped
    from selfqa_feedback_loop import offline
    from provider_budget import provider_budget
    if type(limit) is not int or not 1<=limit<=4 or type(source_limit) is not int or not 1<=source_limit<=2:
        raise ValueError("Invalid bounded shared batch")
    shared=shared_store(orch)
    def status(state,selected=0,executed=0,**extra):
        return {"state":state,"selected":selected,"executed_tasks":executed,
                "publication_authorized":False,"runtime_accepted":False,**extra}
    if research_stopped():
        return status("HOLD_STOPPED")
    # The transaction lock spans this small batch on the disposable database.
    # Unrelated callers still use their existing per-task guard.
    with offline(), provider_budget(15), shared.catalog_execution_guard(CYCLE_KEY) as acquired:
        if not acquired:
            return status("HOLD_BUSY")
        if research_stopped():
            return status("HOLD_STOPPED")
        observation=inspect_batch(orch)
        if observation["state"].startswith("HOLD_"):
            return status(observation["state"])
        tasks=orch.retained_followup_batch(limit=limit,explicit_grants=True)
        if research_stopped():
            return status("HOLD_STOPPED")
        if not tasks:
            return status("IDLE_NO_ELIGIBLE_TASK")
        if (len(tasks)>limit or any(t.get("_retained_recovery") is not True
                or not orch._explicit_candidate_grants(t) for t in tasks)):
            raise RuntimeError("Invalid selected candidate batch")
        by_id={t["task_id"]:t for t in tasks}
        if len(by_id)!=len(tasks):
            raise RuntimeError("Duplicate selected task")
        baseline={}
        for tid,task in by_id.items():
            cid=orch.completion_ledger._completion_id(task)
            keys=(orch.memory._task_key(tid),"completion:"+cid,
                  orch.completion_ledger.attempt_key(task))
            current=shared.current_many(keys)
            if current.get(keys[0],{}).get("revision")!=task.get("_shared_task_revision"):
                return status("HOLD_SELECTION_CHANGED")
            baseline[tid]={k:current[k]["revision"] if k in current else 0 for k in keys}
        start={"target_sha":os.environ["GITHUB_SHA"],"state":"STARTED",
               "selected":list(by_id),"baseline":baseline,"publication_authorized":False}
        revision=observation["revision"]
        if shared.append(RECEIPT_KEY,start,expected_revision=revision)!="COMMITTED":
            raise RuntimeError("Could not confirm batch start")
        result=orch.execute_research_cycle({"research":{"tasks":tasks}},max_tasks=len(tasks),
                    source_limit=source_limit,followup_task_limit=6,require_explicit_grants=True)
        receipts=result["collected"]
        ids=[r["task_id"] for r in receipts]
        executed=result["executed_tasks"]
        if (type(executed) is not int or executed!=len(ids) or len(ids)!=len(set(ids))
                or not set(ids)<={t["task_id"] for t in tasks}
                or result["promoted_claims"]!=0 or result["verified_claims"]!=0):
            raise RuntimeError("Invalid candidate execution receipts")
        completions=[]
        for tid in ids:
            receipt=orch.completion_ledger.get(by_id[tid])
            if not receipt or receipt.get("task_id")!=tid:
                raise RuntimeError("Missing durable completion receipt")
            completions.append({k:receipt[k] for k in ("task_id","completion_id","record_id")})
        end={**start,"state":"REVIEW_REQUIRED","completions":completions}
        if shared.append(RECEIPT_KEY,end,expected_revision=revision+1)!="COMMITTED":
            raise RuntimeError("Could not confirm batch receipt")
        return status("HOLD_STOPPED" if result["stopped"] else
                      "CANDIDATE_BATCH_REVIEW_REQUIRED" if executed else "HOLD_NO_EXECUTION",
                      len(tasks),executed,result=result,receipt_revision=revision+2)


def recovery_review(orch):
    """Connect the actual shared observation to the existing evolution owner."""
    from hdvia_evolution_control import clean_batch_feedback
    return clean_batch_feedback(os.environ.get("GITHUB_SHA"),inspect_batch(orch))


def reconcile_unstarted_batch(orch, *, expected_revision):
    """Explicit stopped QA recovery of an interruption with no durable attempt.

    If even one attempt, task revision or completion changed, do not infer
    that external work was absent. Leave the hold for independent review.
    No source call, task permission change, or automatic restart.
    """
    from contextlib import ExitStack
    from research_task_admission import research_stopped
    shared=shared_store(orch)
    def result(state):
        return {"state":state,"execution_authorized":False,
                "publication_authorized":False,"runtime_accepted":False}
    if type(expected_revision) is not int or expected_revision<1:
        raise ValueError("Exact interrupted receipt revision required")
    if not research_stopped():
        return result("HOLD_STOP_REQUIRED")
    with shared.catalog_execution_guard(CYCLE_KEY) as acquired:
        if not acquired:
            return result("HOLD_BUSY")
        observation=inspect_batch(orch)
        if (observation["state"]!="HOLD_INTERRUPTED_BATCH_REVIEW"
                or observation["revision"]!=expected_revision):
            return result("HOLD_RECOVERY_REVISION_MISMATCH")
        row=shared.current(RECEIPT_KEY)
        if row is None or row["revision"]!=expected_revision:
            return result("HOLD_RECOVERY_REVISION_MISMATCH")
        data=row["payload"]
        selected=data["selected"]
        baseline=data.get("baseline")
        if not isinstance(baseline,dict) or set(baseline)!=set(selected):
            return result("HOLD_BASELINE_MISSING")
        with ExitStack() as guards:
            for tid in sorted(selected):
                if not guards.enter_context(shared.catalog_execution_guard(tid)):
                    return result("HOLD_TASK_BUSY")
            for tid in selected:
                taskkey=orch.memory._task_key(tid)
                current=shared.current(taskkey)
                if current is None:
                    return result("HOLD_TASK_CHANGED")
                task=orch.memory._task_from_checkpoint(current)
                cid=orch.completion_ledger._completion_id(task)
                keys=(taskkey,"completion:"+cid,orch.completion_ledger.attempt_key(task))
                before=baseline[tid]
                if (not isinstance(before,dict) or set(before)!=set(keys)
                        or any(type(v) is not int or v<0 for v in before.values())):
                    return result("HOLD_BASELINE_INVALID")
                rows=shared.current_many(keys)
                after={k:rows[k]["revision"] if k in rows else 0 for k in keys}
                if before!=after or before[taskkey]<1:
                    return result("HOLD_TASK_OR_ATTEMPT_CHANGED")
            if not research_stopped():
                return result("HOLD_STOP_REQUIRED")
            # Retain the old receipt in the append-only journal. Zero
            # completions is not a quality pass and does not restart work.
            end={**data,"state":"REVIEW_REQUIRED","completions":[],
                 "recovery":"NO_NEW_DURABLE_ATTEMPT_OR_COMPLETION"}
            if shared.append(RECEIPT_KEY,end,expected_revision=expected_revision)!="COMMITTED":
                raise RuntimeError("Could not confirm stopped QA reconciliation")
            return result("RECONCILED_UNSTARTED_BATCH")
