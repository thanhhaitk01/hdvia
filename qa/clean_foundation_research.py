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
                "POSTGRES_PRISMA_URL","SUPABASE_DB_URL","HDVIA_PREVIEW_DATABASE_URL","HDVIA_RUNTIME_DATABASE_URL"))):
        raise RuntimeError("Isolated clean-branch research scope required")
    sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    if not re.fullmatch(r"[0-9a-f]{40}",sha) or env.get("GITHUB_SHA")!=sha:
        raise RuntimeError("Exact clean-branch checkout required")
    cfg=conninfo_to_dict(env.get("HDVIA_QA_KNOWLEDGE_DATABASE_URL",""))
    if (cfg.get("host")!="127.0.0.1"
            or not re.fullmatch(r"(?:hdvia_test|hdvia_qa_worker_[0-9a-f]{32})",cfg.get("user",""))
            or not re.fullmatch(r"hdvia_qa_[0-9a-f]{32}",cfg.get("dbname",""))
            or set(cfg)-{"host","port","user","password","dbname","connect_timeout"}
            or cfg.get("port")!=env.get("HDVIA_QA_POSTGRES_PORT","55471")):
        raise RuntimeError("Disposable CI database required")
    return cfg

def require_candidate_epoch(ledger):
    """Only the explicitly selected initialized empty-claim QA epoch.

    Unlike the first-start preflight, legitimate candidate checkpoints may
    exist. Never initialize, reset, migrate or authorize the database here.
    """
    from uuid import UUID
    try:
        expected=UUID(os.environ.get("HDVIA_CLEAN_QA_EPOCH",""))
    except (ValueError,TypeError,AttributeError):
        raise RuntimeError("Explicit clean QA epoch required") from None
    with ledger._connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        ledger._timeouts(conn)
        # The owner is retained only for the disposable historical QA tests.
        # Actual candidate-worker rehearsal uses a distinct LOGIN and checks
        # effective grants before any candidate dispatch.
        from psycopg.conninfo import conninfo_to_dict
        user=conninfo_to_dict(ledger._dsn)["user"]
        if user!="hdvia_test":
            from qa.preview_unified_preflight import worker_permissions
            identity=conn.execute("SELECT current_user,session_user").fetchone()
            membership=conn.execute("""
                SELECT NOT EXISTS (
                    SELECT 1 FROM pg_roles r
                    WHERE pg_has_role(current_user,r.oid,'MEMBER')
                      AND (r.rolsuper OR r.rolcreaterole OR r.rolcreatedb OR r.rolbypassrls))
            """).fetchone()
            if (identity!=(user,user) or membership!=(True,)
                    or not worker_permissions(conn)["worker_permissions_pass"]):
                raise RuntimeError("Clean candidate worker privilege mismatch")
        version=conn.execute(
            "SELECT epoch,generation,ready FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()
        occupied=conn.execute(
            "SELECT EXISTS (SELECT 1 FROM hdvia_knowledge.claim_revision)").fetchone()[0]
    if version!=(expected,1,True) or occupied is not False:
        raise RuntimeError("Clean candidate epoch mismatch")
    return expected


def shared_store(orch):
    """Reject an injected store bound to a different database."""
    from psycopg.conninfo import conninfo_to_dict
    from task_checkpoint_store import PostgresTaskCheckpoints
    cfg=require_scope(os.environ)
    shared=getattr(orch.memory,"_shared",None)
    completion=getattr(orch.completion_ledger,"_shared",None)
    learning=getattr(orch.learning_memory,"_shared",None)
    evidence=getattr(orch.evidence_ledger,"_shared",None)
    if any(not isinstance(s,PostgresTaskCheckpoints)
           or conninfo_to_dict(s._ledger._dsn)!=cfg for s in (shared,completion,learning,evidence)):
        raise RuntimeError("Exact shared checkpoint store required")
    require_candidate_epoch(shared._ledger)
    return shared

def inspect_batch(orch):
    """Reconcile in one read-only DB snapshot, not across mutable reads."""
    from qa.clean_foundation_monitor import inspect_snapshot
    shared=shared_store(orch)
    return inspect_snapshot(shared._ledger,os.environ["GITHUB_SHA"])


def observe_current_batch():
    """Separate read-only QA consumer; never construct an execution engine."""
    from knowledge_ledger import configured_postgres
    from qa.clean_foundation_monitor import inspect_snapshot
    require_scope(os.environ)
    ledger=configured_postgres()
    require_candidate_epoch(ledger)
    return inspect_snapshot(ledger,os.environ["GITHUB_SHA"])


def run_batch(orch, *, limit=2, source_limit=1, official_fixture_review=False,
              require_monitor=False):
    from research_task_admission import research_stopped
    from selfqa_feedback_loop import offline
    from provider_budget import provider_budget
    if type(limit) is not int or not 1<=limit<=4 or type(source_limit) is not int or not 1<=source_limit<=2:
        raise ValueError("Invalid bounded shared batch")
    if type(official_fixture_review) is not bool:
        raise ValueError("Invalid official fixture review policy")
    if type(require_monitor) is not bool:
        raise ValueError("Invalid independent monitor policy")
    shared=shared_store(orch)
    if official_fixture_review:
        from official_document_adapter import require_fixture_dispatch
        require_fixture_dispatch(orch)
    dispatch_options={"official_fixture_review":True} if official_fixture_review else {}
    def status(state,selected=0,executed=0,**extra):
        return {"state":state,"selected":selected,"executed_tasks":executed,
                "publication_authorized":False,"runtime_accepted":False,**extra}
    def monitor_clear():
        if not require_monitor:
            return True
        from qa.preview_security_gate import require_clearance
        try:
            require_clearance(os.environ, os.environ["GITHUB_SHA"])
        except RuntimeError:
            return False
        return True
    if research_stopped():
        return status("HOLD_STOPPED")
    if not monitor_clear():
        return status("HOLD_INDEPENDENT_MONITOR")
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
        tasks=orch.retained_followup_batch(limit=limit,explicit_grants=True,**dispatch_options)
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
        # A closed batch must remain discoverable by the independent
        # reviewer after the current pointer advances. Its exact history is
        # already immutable; retain a content-bound queue pointer before
        # dispatch, without treating archival as an editorial approval.
        if observation["confirmed_completions"]:
            from qa.clean_foundation_monitor import archived_review_key,archived_review_payload
            prior=shared.current(RECEIPT_KEY)
            if (observation["state"]!="BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED"
                    or prior is None or prior["revision"]!=observation["revision"]
                    or inspect_batch(orch)!=observation):
                return status("HOLD_ARCHIVE_INPUT_CHANGED")
            key=archived_review_key(prior["revision"])
            payload=archived_review_payload(prior["revision"],prior["payload"])
            saved=shared.append(key,payload,expected_revision=0)
            retained=shared.current(key)
            if (saved not in {"COMMITTED","ALREADY_CURRENT"} or retained is None
                    or retained["revision"]!=1 or retained["payload"]!=payload
                    or shared.current(RECEIPT_KEY)!=prior or inspect_batch(orch)!=observation):
                return status("HOLD_ARCHIVE_REVIEW_NOT_CONFIRMED")
        # Recheck after selecting tasks, before any durable dispatch receipt.
        if not monitor_clear():
            return status("HOLD_INDEPENDENT_MONITOR")
        if research_stopped():
            return status("HOLD_STOPPED")
        epoch=require_candidate_epoch(shared._ledger)
        start={"target_sha":os.environ["GITHUB_SHA"],"epoch":str(epoch),"state":"STARTED",
               "selected":list(by_id),"baseline":baseline,"publication_authorized":False}
        revision=observation["revision"]
        if shared.append(RECEIPT_KEY,start,expected_revision=revision)!="COMMITTED":
            raise RuntimeError("Could not confirm batch start")
        from contextlib import nullcontext
        from qa.preview_security_gate import monitored_research
        monitor = monitored_research(os.environ, start["target_sha"]) if require_monitor else nullcontext()
        with monitor:
            result=orch.execute_research_cycle({"research":{"tasks":tasks}},max_tasks=len(tasks),
                        source_limit=source_limit,followup_task_limit=6,require_explicit_grants=True,**dispatch_options)
        receipts=result["collected"]
        ids=[r["task_id"] for r in receipts]
        executed=result["executed_tasks"]
        if (type(executed) is not int or executed!=len(ids) or len(ids)!=len(set(ids))
                or not set(ids)<={t["task_id"] for t in tasks}
                or type(result.get("stopped")) is not bool
                or result["promoted_claims"]!=0 or result["verified_claims"]!=0):
            raise RuntimeError("Invalid candidate execution receipts")
        completions=[]
        review_inputs=[]
        for item in receipts:
            tid=item["task_id"]
            task=by_id[tid]
            receipt=orch.completion_ledger.get(task)
            if not receipt or receipt.get("task_id")!=tid:
                raise RuntimeError("Missing durable completion receipt")
            completions.append({k:receipt[k] for k in ("task_id","completion_id","record_id")})
            memory=orch.learning_memory.get_shared(task,item["evaluation"])
            evidence_ids=item["evidence_ledger"].get("evidence_ids",[])
            if (not memory or not isinstance(evidence_ids,list)
                    or len(evidence_ids)>100 or len(set(evidence_ids))!=len(evidence_ids)):
                raise RuntimeError("Invalid retained review inputs")
            for eid in evidence_ids:
                evidence=orch.evidence_ledger.get_shared(eid)
                if (not evidence or any(evidence.get(k)!=task.get(k)
                        for k in ("entity_id","domain","question","topic_id","related_entity_id"))):
                    raise RuntimeError("Missing exact candidate evidence")
            review_inputs.append({"task_id":tid,"completion_id":receipt["completion_id"],
                     "record_id":receipt["record_id"],"memory_id":memory["memory_id"],
                     "evidence_ids":evidence_ids,"quality_state":receipt.get("quality_state")})
        stopped=result["stopped"] or research_stopped()
        disposition=("STOPPED" if stopped else "NO_EXECUTION" if executed==0
                     else "PARTIAL" if executed<len(tasks) else "FULL")
        end={**start,"state":"REVIEW_REQUIRED","completions":completions,
             "review_inputs":review_inputs,"disposition":disposition}
        # Persist the exact proposed close before the final CAS. If the
        # closing write is interrupted, a stopped worker can recover from
        # the immutable candidate, not from a replayed provider call.
        from qa.clean_foundation_monitor import prepared_close_key
        prepared_key=prepared_close_key(revision+1)
        prepared={"start_revision":revision+1,"close":end}
        if shared.append(prepared_key,prepared,expected_revision=0)!="COMMITTED":
            raise RuntimeError("Could not confirm prepared batch close")
        if shared.append(RECEIPT_KEY,end,expected_revision=revision+1)!="COMMITTED":
            raise RuntimeError("Could not confirm batch receipt")
        # Return the same durable interpretation the independent observer
        # uses, including any missing or changed attempt/completion receipts.
        observed=inspect_batch(orch)
        state=(observed["state"] if observed["state"].startswith("HOLD_")
               else "CANDIDATE_BATCH_REVIEW_REQUIRED")
        return status(state,len(tasks),executed,result=result,receipt_revision=revision+2)


def recover_prepared_batch(orch, *, expected_revision):
    """Restore only a validated, already prepared close in stopped QA.

    The actual executor is never invoked. An incomplete or altered record
    stays held. A restored partial/stopped receipt retains its original
    disposition and must follow the existing reconciliation rules.
    """
    from contextlib import ExitStack
    from research_task_admission import research_stopped
    from qa.clean_foundation_monitor import prepared_close_key,inspect_prepared_close
    shared=shared_store(orch)
    key=prepared_close_key(expected_revision)
    def result(state,**extra):
        return {"state":state,"provider_calls":0,"execution_authorized":False,
                "publication_authorized":False,"runtime_accepted":False,**extra}
    if not research_stopped():
        return result("HOLD_STOP_REQUIRED")
    with shared.catalog_execution_guard(CYCLE_KEY) as acquired:
        if not acquired:
            return result("HOLD_BUSY")
        observation=inspect_batch(orch)
        if (observation["state"]!="HOLD_INTERRUPTED_BATCH_REVIEW"
                or observation["revision"]!=expected_revision):
            return result("HOLD_RECOVERY_REVISION_MISMATCH")
        start=shared.current(RECEIPT_KEY)
        if start is None or start["revision"]!=expected_revision:
            return result("HOLD_RECOVERY_REVISION_MISMATCH")
        candidate=shared.current(key)
        if candidate is None or candidate["revision"]!=1:
            return result("HOLD_INVALID_PREPARED_CLOSE")
        with ExitStack() as guards:
            for tid in sorted(start["payload"]["selected"]):
                if not guards.enter_context(shared.catalog_execution_guard(tid)):
                    return result("HOLD_TASK_BUSY")
            sha=os.environ["GITHUB_SHA"]
            verified=inspect_prepared_close(shared._ledger,sha,start_revision=expected_revision)
            dispositions={
                "PREPARED_FULL_REVIEW_REQUIRED":"BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED",
                "PREPARED_PARTIAL_REVIEW_REQUIRED":"HOLD_PARTIAL_BATCH",
                "PREPARED_STOPPED_REVIEW_REQUIRED":"HOLD_STOPPED_BATCH",
                "PREPARED_NO_EXECUTION_REVIEW_REQUIRED":"HOLD_NO_EXECUTION",
            }
            if verified["state"] not in dispositions:
                return result(verified["state"])
            if (shared.current(RECEIPT_KEY)!=start or shared.current(key)!=candidate
                    or inspect_batch(orch)!=observation):
                return result("HOLD_RECOVERY_INPUT_CHANGED")
            if not research_stopped():
                return result("HOLD_STOP_REQUIRED")
            if shared.append(RECEIPT_KEY,candidate["payload"]["close"],
                             expected_revision=expected_revision)!="COMMITTED":
                raise RuntimeError("Could not restore prepared batch close")
            confirmed=inspect_batch(orch)
            if (confirmed["revision"]!=expected_revision+1
                    or confirmed["state"]!=dispositions[verified["state"]]
                    or confirmed["confirmed_completions"]!=verified["confirmed_completions"]):
                return result("HOLD_RECOVERY_RECEIPT_NOT_CONFIRMED")
            return result("RESTORED_PREPARED_BATCH",confirmed_completions=confirmed["confirmed_completions"],
                          receipt_revision=confirmed["revision"],restored_state=confirmed["state"])


def recovery_review(orch):
    """Connect the actual shared observation to the existing evolution owner."""
    from hdvia_evolution_control import clean_batch_feedback
    from qa.clean_foundation_monitor import inspect_prepared_close
    shared=shared_store(orch)
    sha=os.environ["GITHUB_SHA"]
    observation=inspect_batch(orch)
    plan=clean_batch_feedback(sha,observation)
    if observation["state"]=="HOLD_INTERRUPTED_BATCH_REVIEW":
        prepared=inspect_prepared_close(shared._ledger,sha,start_revision=observation["revision"])
        if (prepared["state"] in {"PREPARED_FULL_REVIEW_REQUIRED","PREPARED_PARTIAL_REVIEW_REQUIRED",
                                 "PREPARED_STOPPED_REVIEW_REQUIRED","PREPARED_NO_EXECUTION_REVIEW_REQUIRED"}
                and inspect_batch(orch)==observation):
            return {**plan,"next_action":"RESTORE_EXACT_PREPARED_CLOSE_WHILE_STOPPED",
                    "prepared_observation":prepared}
    return plan


def reconcile_unstarted_batch(orch, *, expected_revision):
    """Explicit stopped QA recovery of an interruption or empty closed batch.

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
        if (observation["state"] not in {"HOLD_INTERRUPTED_BATCH_REVIEW",
                    "HOLD_NO_EXECUTION","HOLD_STOPPED_BATCH"}
                or observation["revision"]!=expected_revision):
            return result("HOLD_RECOVERY_REVISION_MISMATCH")
        row=shared.current(RECEIPT_KEY)
        if row is None or row["revision"]!=expected_revision:
            return result("HOLD_RECOVERY_REVISION_MISMATCH")
        data=row["payload"]
        # An already closed batch may only use this narrow recovery when
        # both the declared and independently reconciled outcomes are empty.
        closed=data.get("state")=="REVIEW_REQUIRED"
        if closed and (data.get("disposition") not in {"NO_EXECUTION","STOPPED"}
                       or data.get("completions")!=[] or data.get("review_inputs")!=[]
                       or observation["confirmed_completions"]!=0):
            return result("HOLD_RECOVERY_NOT_EMPTY")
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
                 "review_inputs":[],"disposition":"RECOVERED_UNSTARTED",
                 "recovery":"NO_NEW_DURABLE_ATTEMPT_OR_COMPLETION"}
            if closed:
                end["recovered_closed_revision"]=expected_revision
            if shared.append(RECEIPT_KEY,end,expected_revision=expected_revision)!="COMMITTED":
                raise RuntimeError("Could not confirm stopped QA reconciliation")
            confirmed=inspect_batch(orch)
            if (confirmed["revision"]!=expected_revision+1
                    or confirmed["state"]!="BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED"
                    or confirmed["confirmed_completions"]!=0):
                return result("HOLD_RECOVERY_RECEIPT_NOT_CONFIRMED")
            return result("RECONCILED_UNSTARTED_BATCH")


def _review_context(orch,shared,receipt_revision):
    """Exact current or explicitly archived candidate review context.

    Archived review never implicitly overrides the current receipt. Its
    completed task, attempt, learning and evidence revisions are checked by
    the same read-only observer each time the context is consumed.
    """
    from qa.clean_foundation_monitor import inspect_archived_batch
    if receipt_revision is not None:
        observed=inspect_archived_batch(shared._ledger,os.environ["GITHUB_SHA"],
                                        receipt_revision=receipt_revision)
        if observed["state"]!="ARCHIVED_EDITORIAL_REVIEW_REQUIRED":
            return observed,None
        return observed,{"revision":observed["revision"],"receipt_sha256":observed["receipt_sha256"],
                         "review_inputs":observed["review_inputs"],"task_revisions":observed["task_revisions"]}
    observed=inspect_batch(orch)
    batch=shared.current(RECEIPT_KEY)
    if batch is None or batch["revision"]!=observed["revision"]:
        return observed,None
    import json
    from hashlib import sha256
    data=batch["payload"]
    digest=sha256(json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf8")).hexdigest()
    inputs=data.get("review_inputs",[])
    revisions={}
    if observed["state"]=="BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED":
        revisions={i["task_id"]:data["baseline"][i["task_id"]][orch.memory._task_key(i["task_id"])] for i in inputs}
    return observed,{"revision":batch["revision"],"receipt_sha256":digest,
                     "review_inputs":inputs,"task_revisions":revisions}


def _monitor_connection(monitor_dsn):
    from psycopg.conninfo import conninfo_to_dict
    from knowledge_ledger import PostgresKnowledgeLedger
    cfg=require_scope(os.environ)
    other=conninfo_to_dict(monitor_dsn)
    login=other.get("user","")
    if (not re.fullmatch(r"hdvia_qa_monitor_[0-9a-f]{32}",login)
            or login==cfg["user"]
            or set(other)-{"host","port","user","password","dbname","connect_timeout"}
            or any(other.get(k)!=cfg.get(k) for k in ("host","port","dbname"))):
        raise RuntimeError("Distinct disposable monitor login required")
    return PostgresKnowledgeLedger(monitor_dsn),login


def retain_monitor_feedback(orch, *, monitor_dsn, receipt_revision=None):
    """A distinct read-only disposable login observes; worker retains a plan.

    This is a QA handoff, not signed independent clearance. All returned
    plans remain non-authoritative, bound to the exact epoch and receipt
    revision. The monitor itself never writes or executes research.
    """
    from knowledge_ledger import LedgerUnavailable
    from qa.clean_foundation_monitor import inspect_snapshot,inspect_archived_batch
    from hdvia_evolution_control import clean_batch_feedback
    from hashlib import sha256
    import json

    shared=shared_store(orch)
    monitor,login=_monitor_connection(monitor_dsn)

    def held(state):
        return {"state":state,"execution_authorized":False,
                "publication_authorized":False,"release_authorized":False,
                "independent_monitor_verified":False}
    with shared.catalog_execution_guard(CYCLE_KEY) as acquired:
        if not acquired:
            return held("HOLD_BUSY")
        epoch=require_candidate_epoch(shared._ledger)
        sha=os.environ["GITHUB_SHA"]
        args={"require_limited_role":True,"expected_login":login,"expected_epoch":epoch}
        observed=(inspect_snapshot(monitor,sha,**args) if receipt_revision is None else
                  inspect_archived_batch(monitor,sha,receipt_revision=receipt_revision,**args))
        if observed["state"] in {"HOLD_MONITOR_PRIVILEGES","HOLD_MONITOR_IDENTITY",
                                  "HOLD_FOUNDATION_EPOCH"}:
            return held(observed["state"])
        current,batch=_review_context(orch,shared,receipt_revision)
        if observed!=current:
            return held("HOLD_OBSERVATION_CHANGED")
        if observed["revision"]==0:
            return held("HOLD_MISSING_BATCH_RECEIPT")
        if batch is None or batch["revision"]!=observed["revision"]:
            return held(observed["state"] if observed["state"].startswith("HOLD_") else "HOLD_OBSERVATION_CHANGED")
        digest=batch["receipt_sha256"]
        plan=clean_batch_feedback(sha,observed)
        payload={"target_sha":sha,"epoch":str(epoch),
                 "receipt_revision":observed["revision"],"receipt_sha256":digest,
                 "observation":observed,"plan":plan,
                 "state":"REVIEW_PLAN_RETAINED","execution_authorized":False,
                 "publication_authorized":False,"release_authorized":False,
                 "independent_monitor_verified":False}
        # Different observed states at the same batch revision may reflect
        # subsequent attempt/completion changes. Never overwrite an old plan.
        key="foundation:monitor-feedback:"+sha256(json.dumps(
            payload,sort_keys=True,separators=(",",":"),ensure_ascii=False
        ).encode("utf8")).hexdigest()
        saved=shared.append(key,payload,expected_revision=0)
        retained=shared.current(key)
        if (saved not in {"COMMITTED","ALREADY_CURRENT"}
                or retained is None or retained["revision"]!=1
                or retained["payload"]!=payload):
            raise LedgerUnavailable("Monitor feedback handoff not confirmed")
        if _review_context(orch,shared,receipt_revision)!=(observed,batch):
            return held("HOLD_OBSERVATION_CHANGED")
        return {**payload,"feedback_key":key}


def retest_unpublished_candidate(orch, *, feedback_key, task_id, receipt_revision=None):
    """Actual offline answer negative control for a retained candidate.

    Does not enable a historical/manual answer scope, inject candidate
    facts into the answer, or certify answer quality. Only the clean CI
    empty-claim epoch is accepted. Return diagnostics, not answer content.
    """
    import json
    from hashlib import sha256
    from conversation_engine import ConversationIntelligenceEngine
    from knowledge_layer import _request_ledger
    from selfqa_feedback_loop import offline
    from provider_budget import provider_budget
    from hdvia_evolution_control import clean_batch_feedback
    shared=shared_store(orch)
    def digest(value):
        return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),
                                  ensure_ascii=False).encode("utf8")).hexdigest()
    def report(state,**extra):
        return {"state":state,"actual_answer_retested":False,"quality_gap_closed":False,
                "publication_authorized":False,"release_authorized":False,
                "execution_authorized":False,**extra}
    if not isinstance(feedback_key,str) or not re.fullmatch(
            r"foundation:monitor-feedback:[0-9a-f]{64}",feedback_key):
        raise ValueError("Exact feedback identity required")
    if not isinstance(task_id,str) or not task_id:
        raise ValueError("Exact task identity required")
    if any(os.environ.get(k,"0")!="0" for k in
           ("HDVIA_BETA3_COGNITION_PREVIEW","HDVIA_PREVIEW_TYPED_SEED",
            "HDVIA_PRODUCTION_LEDGER_READ","HDVIA_AI_AUTO_ENRICH",
            "HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH")):
        return report("HOLD_NONISOLATED_ANSWER")
    with shared.catalog_execution_guard(CYCLE_KEY) as acquired:
        if not acquired:
            return report("HOLD_BUSY")
        observed,batch=_review_context(orch,shared,receipt_revision)
        if observed["state"] not in {"BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED","ARCHIVED_EDITORIAL_REVIEW_REQUIRED"}:
            return report(observed["state"])
        feedback=shared.current(feedback_key)
        if feedback is None or feedback["revision"]!=1 or batch is None:
            return report("HOLD_REVIEW_FEEDBACK_MISSING")
        saved=feedback["payload"]
        sha=os.environ["GITHUB_SHA"]
        epoch=require_candidate_epoch(shared._ledger)
        if (feedback_key!="foundation:monitor-feedback:"+digest(saved)
                or saved.get("target_sha")!=sha or saved.get("epoch")!=str(epoch)
                or saved.get("receipt_revision")!=batch["revision"]
                or saved.get("receipt_sha256")!=batch["receipt_sha256"]
                or saved.get("observation")!=observed
                or saved.get("plan")!=clean_batch_feedback(sha,observed)
                or saved.get("state")!="REVIEW_PLAN_RETAINED"
                or any(saved.get(k) is not False for k in
                       ("execution_authorized","publication_authorized",
                        "release_authorized","independent_monitor_verified"))):
            return report("HOLD_STALE_REVIEW_FEEDBACK")
        inputs=[i for i in batch["review_inputs"] if i["task_id"]==task_id]
        if len(inputs)!=1:
            return report("HOLD_EXACT_TASK_REVIEW_MISSING")
        item=inputs[0]
        checkpoint=shared.current(orch.memory._task_key(task_id))
        if checkpoint is None:
            return report("HOLD_TASK_CHANGED")
        task=orch.memory._task_from_checkpoint(checkpoint)
        if checkpoint["revision"]!=batch["task_revisions"].get(task_id):
            return report("HOLD_TASK_CHANGED")
        question=task.get("question")
        if not isinstance(question,str) or not 0<len(question)<=2500:
            return report("HOLD_INVALID_RETEST_QUESTION")
        candidate_rows=[orch.evidence_ledger.get_shared(eid) for eid in item["evidence_ids"]]
        if not candidate_rows or any(row is None for row in candidate_rows):
            return report("HOLD_NO_CANDIDATE_EVIDENCE")
        before=shared._ledger.snapshot()
        if before!=():
            return report("HOLD_NONEMPTY_PUBLIC_LEDGER")
        # Freeze only the actual public ledger. Candidate evidence is never
        # supplied to the synthesizer. Legacy recognition/reference routes
        # remain unchanged and are not judged to be correct by this control.
        token=_request_ledger.set([(None,before)])
        try:
            with offline(),provider_budget(15):
                answer=ConversationIntelligenceEngine().answer(
                    question,allow_inline_research=False)
        finally:
            _request_ledger.reset(token)
        if not isinstance(answer,dict) or not isinstance(answer.get("answer"),str):
            return report("HOLD_INVALID_ANSWER_RECEIPT")
        after=shared._ledger.snapshot()
        if (after!=before or _review_context(orch,shared,receipt_revision)!=(observed,batch)
                or shared.current(feedback_key)!=feedback
                or shared.current(orch.memory._task_key(task_id))!=checkpoint
                or [orch.evidence_ledger.get_shared(eid) for eid in item["evidence_ids"]]!=candidate_rows):
            return report("HOLD_RETEST_INPUT_CHANGED")
        # This conservative negative control detects exact candidate IDs,
        # source URLs, or long literal excerpts leaking into public output.
        # It does not certify semantic correctness or general non-leakage.
        visible=json.dumps({"answer":answer["answer"],"sources":answer.get("sources"),
                            "knowledge_evidence":answer.get("knowledge_evidence")},
                           ensure_ascii=False,sort_keys=True)
        probes=set(item["evidence_ids"])
        for row in candidate_rows:
            url=row.get("source_url")
            if isinstance(url,str) and url:
                probes.add(url)
            excerpt=row.get("value_excerpt")
            if isinstance(excerpt,str) and len(excerpt.strip())>=20:
                probes.add(excerpt.strip())
        leaked=any(value in visible for value in probes)
        diagnostic=report("HOLD_UNPUBLISHED_CANDIDATE_VISIBLE" if leaked else
                      "CANDIDATE_NEGATIVE_CONTROL_PASSED",
                      actual_answer_retested=True,
                      answer_sha256=digest(visible),candidate_count=len(candidate_rows),
                      exact_candidate_visible=leaked,public_ledger_unchanged=True,
                      receipt_revision=batch["revision"],task_id=task_id,
                      retest_executed=True)
        # Process 27 receives a durable, content-addressed diagnostic. It
        # contains no raw answer or candidate text. Repeating an identical
        # observation cannot create another revision or authorize a claim.
        payload={"target_sha":sha,"epoch":str(epoch),"feedback_key":feedback_key,
                 "receipt_revision":batch["revision"],"task_id":task_id,
                 "process_id":"28" if leaked else "27","diagnostic":diagnostic,
                 "execution_authorized":False,"publication_authorized":False,
                 "release_authorized":False}
        key="foundation:candidate-retest:"+digest(payload)
        saved=shared.append(key,payload,expected_revision=0)
        retained=shared.current(key)
        if (saved not in {"COMMITTED","ALREADY_CURRENT"} or retained is None
                or retained["revision"]!=1 or retained["payload"]!=payload):
            return report("HOLD_RETEST_RECEIPT_NOT_CONFIRMED")
        if (_review_context(orch,shared,receipt_revision)!=(observed,batch)
                or shared.current(feedback_key)!=feedback):
            return report("HOLD_RETEST_INPUT_CHANGED")
        return {**diagnostic,"retest_key":key}


def review_retained_retest(orch, *, retest_key, receipt_revision=None):
    """Process 27/28 consumes a current, exact diagnostic after restart.

    This is a local QA review instruction, not editorial acceptance or an
    independently signed result. No task execution, claim or policy write.
    """
    import json
    from hashlib import sha256
    from hdvia_evolution_control import clean_batch_feedback
    shared=shared_store(orch)
    def digest(value):
        return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),
                                 ensure_ascii=False).encode("utf8")).hexdigest()
    def result(state,process="28",**extra):
        return {"state":state,"process_id":process,"execution_authorized":False,
                "publication_authorized":False,"release_authorized":False,
                "quality_gaps_closed":0,**extra}
    if not isinstance(retest_key,str) or not re.fullmatch(
            r"foundation:candidate-retest:[0-9a-f]{64}",retest_key):
        raise ValueError("Exact retained retest identity required")
    with shared.catalog_execution_guard(CYCLE_KEY) as acquired:
        if not acquired:
            return result("HOLD_BUSY")
        observed,batch=_review_context(orch,shared,receipt_revision)
        if observed["state"] not in {"BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED","ARCHIVED_EDITORIAL_REVIEW_REQUIRED"}:
            return result("HOLD_STALE_RETEST")
        saved=shared.current(retest_key)
        if batch is None or saved is None or saved["revision"]!=1:
            return result("HOLD_RETEST_RECEIPT_MISSING")
        payload=saved["payload"]
        sha=os.environ["GITHUB_SHA"]
        epoch=str(require_candidate_epoch(shared._ledger))
        if (retest_key!="foundation:candidate-retest:"+digest(payload)
                or payload.get("target_sha")!=sha or payload.get("epoch")!=epoch
                or payload.get("receipt_revision")!=batch["revision"]
                or batch["revision"]!=observed["revision"]
                or any(payload.get(k) is not False for k in
                       ("execution_authorized","publication_authorized","release_authorized"))):
            return result("HOLD_STALE_RETEST")
        feedback_key=payload.get("feedback_key")
        if not isinstance(feedback_key,str) or not re.fullmatch(
                r"foundation:monitor-feedback:[0-9a-f]{64}",feedback_key):
            return result("HOLD_INVALID_RETEST")
        feedback=shared.current(feedback_key)
        if feedback is None or feedback["revision"]!=1:
            return result("HOLD_RETEST_RECEIPT_MISSING")
        plan=feedback["payload"]
        if (feedback_key!="foundation:monitor-feedback:"+digest(plan)
                or plan.get("target_sha")!=sha or plan.get("epoch")!=epoch
                or plan.get("receipt_revision")!=batch["revision"]
                or plan.get("receipt_sha256")!=batch["receipt_sha256"]
                or plan.get("observation")!=observed
                or plan.get("plan")!=clean_batch_feedback(sha,observed)
                or plan.get("state")!="REVIEW_PLAN_RETAINED"
                or any(plan.get(k) is not False for k in
                       ("execution_authorized","publication_authorized","release_authorized",
                        "independent_monitor_verified"))):
            return result("HOLD_STALE_RETEST")
        diagnostic=payload.get("diagnostic")
        task_id=payload.get("task_id")
        inputs=[i for i in batch["review_inputs"] if i["task_id"]==task_id]
        if (not isinstance(diagnostic,dict) or len(inputs)!=1
                or diagnostic.get("task_id")!=task_id
                or diagnostic.get("receipt_revision")!=batch["revision"]
                or type(diagnostic.get("candidate_count")) is not int
                or diagnostic["candidate_count"]!=len(inputs[0]["evidence_ids"])
                or diagnostic["candidate_count"]<1
                or not isinstance(diagnostic.get("answer_sha256"),str)
                or not re.fullmatch(r"[0-9a-f]{64}",diagnostic["answer_sha256"])
                or any(diagnostic.get(k) is not True for k in
                       ("actual_answer_retested","public_ledger_unchanged","retest_executed"))
                or any(diagnostic.get(k) is not False for k in
                       ("quality_gap_closed","execution_authorized","publication_authorized","release_authorized"))
                or type(diagnostic.get("exact_candidate_visible")) is not bool):
            return result("HOLD_INVALID_RETEST")
        leaked=diagnostic["exact_candidate_visible"]
        process="28" if leaked else "27"
        expected="HOLD_UNPUBLISHED_CANDIDATE_VISIBLE" if leaked else "CANDIDATE_NEGATIVE_CONTROL_PASSED"
        if payload.get("process_id")!=process or diagnostic.get("state")!=expected:
            return result("HOLD_INVALID_RETEST")
        if (_review_context(orch,shared,receipt_revision)!=(observed,batch)
                or shared.current(feedback_key)!=feedback or shared.current(retest_key)!=saved):
            return result("HOLD_STALE_RETEST")
        return result("HOLD_CANDIDATE_VISIBILITY" if leaked else "RETEST_REVIEW_REQUIRED",
                      process,receipt_revision=batch["revision"],retest_key=retest_key,
                      next_action="INVESTIGATE_CANDIDATE_VISIBILITY" if leaked else
                                  "INDEPENDENT_EDITORIAL_REVIEW_REQUIRED")


def review_archived_queue(orch,*,monitor_dsn,after_revision=0,limit=2):
    """Bounded QA review pass over old batches, no source calls or publication.

    Cursor is a scan position, never a decision to clear editorial holds.
    All retained feedback/retests remain content-bound and restartable.
    """
    from qa.clean_foundation_monitor import list_archived_reviews
    from research_task_admission import research_stopped
    if type(limit) is not int or not 1<=limit<=4:
        raise ValueError("Invalid bounded archived review limit")
    shared=shared_store(orch)
    monitor,login=_monitor_connection(monitor_dsn)
    epoch=require_candidate_epoch(shared._ledger)
    def report(state,rows=(),cursor=after_revision,more=False,blocked=None):
        receipt={"state":state,"rows":list(rows),"next_cursor":cursor,"has_more":more,
                "provider_calls":0,"quality_gaps_closed":0,"execution_authorized":False,
                "publication_authorized":False,"release_authorized":False}
        if blocked is not None:
            receipt["blocked_review"]=blocked
        return receipt
    if research_stopped():
        return report("HOLD_STOPPED")
    queue=list_archived_reviews(monitor,os.environ["GITHUB_SHA"],after_revision=after_revision,
                    limit=limit,require_limited_role=True,expected_login=login,expected_epoch=epoch)
    if queue["state"]!="ARCHIVED_REVIEWS_REQUIRE_INSPECTION":
        return report(queue["state"])
    rows=[]
    cursor=after_revision
    for revision in queue["revisions"]:
        if research_stopped():
            return report("HOLD_STOPPED",rows,cursor,True)
        feedback=retain_monitor_feedback(orch,monitor_dsn=monitor_dsn,receipt_revision=revision)
        if feedback["state"]!="REVIEW_PLAN_RETAINED":
            return report("HOLD_ARCHIVED_REVIEW_INCOMPLETE",rows,cursor,True,
                          {"receipt_revision":revision,"state":feedback["state"]})
        items=[]
        for item in feedback["observation"]["review_inputs"]:
            if research_stopped():
                return report("HOLD_STOPPED",rows,cursor,True)
            result=retest_unpublished_candidate(orch,feedback_key=feedback["feedback_key"],
                                          task_id=item["task_id"],receipt_revision=revision)
            decision=(review_retained_retest(orch,retest_key=result["retest_key"],receipt_revision=revision)
                      if result.get("retest_key") else result)
            if decision["state"]!="RETEST_REVIEW_REQUIRED":
                return report("HOLD_ARCHIVED_REVIEW_INCOMPLETE",rows,cursor,True,
                              {"receipt_revision":revision,"task_id":item["task_id"],
                               "state":decision["state"],"retest_key":result.get("retest_key")})
            items.append({"task_id":item["task_id"],"retest_key":result.get("retest_key"),
                          "state":decision["state"],"process_id":decision["process_id"]})
        rows.append({"receipt_revision":revision,"state":"EDITORIAL_REVIEW_REQUIRED",
                     "feedback_key":feedback["feedback_key"],"items":items})
        cursor=revision
    return report("ARCHIVED_REVIEW_PASS_RETAINED",rows,cursor,queue["has_more"])


def reconcile_partial_batch(orch, *, expected_revision):
    """Stopped QA reconciliation of an exact partial or fully stopped batch.

    Preserve completed candidate outcomes and require all uncompleted tasks
    to have their original revisions and no new attempts. No authority is
    granted, no work is replayed and no quality gap is closed.
    """
    from contextlib import ExitStack
    from research_task_admission import research_stopped
    shared=shared_store(orch)
    def result(state):
        return {"state":state,"execution_authorized":False,
                "publication_authorized":False,"runtime_accepted":False}
    if type(expected_revision) is not int or expected_revision<2:
        raise ValueError("Exact closed receipt revision required")
    if not research_stopped():
        return result("HOLD_STOP_REQUIRED")
    with shared.catalog_execution_guard(CYCLE_KEY) as acquired:
        if not acquired:
            return result("HOLD_BUSY")
        observation=inspect_batch(orch)
        if (observation["state"] not in {"HOLD_PARTIAL_BATCH","HOLD_STOPPED_BATCH"}
                or observation["revision"]!=expected_revision
                or observation["confirmed_completions"]<1):
            return result("HOLD_RECOVERY_REVISION_MISMATCH")
        row=shared.current(RECEIPT_KEY)
        if row is None or row["revision"]!=expected_revision:
            return result("HOLD_RECOVERY_REVISION_MISMATCH")
        data=row["payload"]
        if (data.get("state")!="REVIEW_REQUIRED"
                or data.get("disposition") not in {"PARTIAL","STOPPED"}
                or not 0<len(data["completions"])<=len(data["selected"])):
            return result("HOLD_RECOVERY_NOT_PARTIAL")
        stopped_full=len(data["completions"])==len(data["selected"])
        if stopped_full and data["disposition"]!="STOPPED":
            return result("HOLD_RECOVERY_NOT_PARTIAL")
        with ExitStack() as guards:
            for tid in sorted(data["selected"]):
                if not guards.enter_context(shared.catalog_execution_guard(tid)):
                    return result("HOLD_TASK_BUSY")
            # The observer checks exact task revisions, one new durable
            # attempt and completion per executed task, retained evidence,
            # and unchanged attempt/completion revisions for every other task.
            if inspect_batch(orch)!=observation or shared.current(RECEIPT_KEY)!=row:
                return result("HOLD_RECOVERY_INPUT_CHANGED")
            if not research_stopped():
                return result("HOLD_STOP_REQUIRED")
            end={**data,"disposition":"RECOVERED_STOPPED_FULL" if stopped_full else "RECOVERED_PARTIAL",
                 "recovery":"EXACT_ALL_COMPLETED_WHILE_STOPPED" if stopped_full else "EXACT_COMPLETED_AND_UNSTARTED_TASKS",
                 "recovered_closed_revision":expected_revision}
            if shared.append(RECEIPT_KEY,end,expected_revision=expected_revision)!="COMMITTED":
                raise RuntimeError("Could not confirm partial reconciliation")
            confirmed=inspect_batch(orch)
            if (confirmed["revision"]!=expected_revision+1
                    or confirmed["state"]!="BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED"
                    or confirmed["confirmed_completions"]!=observation["confirmed_completions"]):
                return result("HOLD_RECOVERY_RECEIPT_NOT_CONFIRMED")
            return result("RECONCILED_STOPPED_FULL_BATCH" if stopped_full else "RECONCILED_PARTIAL_BATCH")
