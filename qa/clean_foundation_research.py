"""Bounded shared research coordination on disposable 1.0 CI only.

The actual orchestrator selects durable tasks and rechecks their retained
revision, rights, cooldown and per-task database lock. This entry point
adds a same-database cycle guard. It cannot grant a source permission or
enable a production/online worker.
"""
import os
import re
from pathlib import Path

CYCLE_KEY="foundation:retained-research-cycle"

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
    cfg=conninfo_to_dict(env.get("HDVIA_QA_KNOWLEDGE_DATABASE_URL",""))
    if (cfg.get("host")!="127.0.0.1" or cfg.get("user")!="hdvia_test"
            or not re.fullmatch(r"hdvia_qa_[0-9a-f]{32}",cfg.get("dbname",""))
            or cfg.get("hostaddr") or cfg.get("service")):
        raise RuntimeError("Disposable CI database required")
    return cfg

def run_batch(orch, *, limit=2, source_limit=1):
    from research_task_admission import research_stopped
    from selfqa_feedback_loop import offline
    from provider_budget import provider_budget
    from task_checkpoint_store import PostgresTaskCheckpoints
    require_scope(os.environ)
    if type(limit) is not int or not 1<=limit<=4 or type(source_limit) is not int or not 1<=source_limit<=2:
        raise ValueError("Invalid bounded shared batch")
    shared=getattr(orch.memory,"_shared",None)
    if not isinstance(shared,PostgresTaskCheckpoints):
        raise RuntimeError("Shared checkpoint store required")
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
        tasks=orch.retained_followup_batch(limit=limit,explicit_grants=True)
        if research_stopped():
            return status("HOLD_STOPPED")
        if not tasks:
            return status("IDLE_NO_ELIGIBLE_TASK")
        if (len(tasks)>limit or any(t.get("_retained_recovery") is not True
                or not orch._explicit_candidate_grants(t) for t in tasks)):
            raise RuntimeError("Invalid selected candidate batch")
        result=orch.execute_research_cycle({"research":{"tasks":tasks}},max_tasks=len(tasks),
                    source_limit=source_limit,followup_task_limit=6)
        receipts=result["collected"]
        ids=[r["task_id"] for r in receipts]
        executed=result["executed_tasks"]
        if (type(executed) is not int or executed!=len(ids) or len(ids)!=len(set(ids))
                or not set(ids)<={t["task_id"] for t in tasks}
                or result["promoted_claims"]!=0 or result["verified_claims"]!=0):
            raise RuntimeError("Invalid candidate execution receipts")
        return status("HOLD_STOPPED" if result["stopped"] else
                      "CANDIDATE_BATCH_REVIEW_REQUIRED" if executed else "HOLD_NO_EXECUTION",
                      len(tasks),executed,result=result)
