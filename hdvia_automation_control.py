"""HDVIA 1.0: bounded, local-only control loop for candidate research.

The existing research coordinator owns task identity and prioritization.
This module provides control processes 21–26: dependency scheduling, output
gates, resource limits, durable checkpoints/recovery, progress measurement,
and fail-closed safety. No network, application database, code modification,
credential processing, publication, account approval or deployment is allowed.
SQLite here is an isolated QA checkpoint, not a production scheduler.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import time
import uuid

STAGES = ("SOURCE_TRIAGE", "REVIEW_PLAN", "RESEARCH_FEEDBACK")
MAX_CELLS = 1360
MAX_ATTEMPTS = 3
MAX_STARTS = 1500
LEASE_SECONDS = 120

def require(ok, message):
    if not ok:
        raise ValueError(message)

def validate_resource_budget(max_starts, max_seconds, workers=1):
    """One admission contract for serial and parallel isolated work."""
    require(type(workers) is int and 1 <= workers <= 4, "invalid worker budget")
    require(type(max_starts) is int and 1 <= max_starts <= MAX_STARTS, "invalid work budget")
    require(type(max_seconds) in (float, int) and math.isfinite(max_seconds)
            and 0 < max_seconds <= 120, "invalid time budget")


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

def digest(value):
    return hashlib.sha256(encode(value).encode("utf8")).hexdigest()

def read_json(path):
    require(path.stat().st_size <= 20_000_000, "input too large")
    return json.loads(path.read_text(encoding="utf8"))

def index(rows, key):
    require(isinstance(rows,list), "rows must be a list")
    result = {}
    for row in rows:
        require(isinstance(row,dict), "invalid row")
        ident = row.get(key)
        require(isinstance(ident,str) and bool(ident) and ident not in result, "missing or duplicate identity")
        result[ident] = row
    return result

def task_inputs(queue, triage, *, feedback=False):
    require(queue.get("mode")=="PLANNING_ONLY" and queue.get("formal_acceptance")=="LOCKED" and queue.get("published_facts")==0 and queue.get("verified_facts")==0 and queue.get("production_write") is False, "invalid queue scope")
    require(triage.get("mode")=="SOURCE_CONTENT_TRIAGE_ONLY" and triage.get("formal_acceptance")=="LOCKED" and triage.get("verified_facts")==0 and triage.get("publication_authorized") is False and triage.get("original_claim_review_required") is True, "invalid triage scope")
    tasks = index(queue.get("tasks"),"cell_id")
    screened = index(triage.get("rows"),"cell_id")
    require(len(tasks)<=MAX_CELLS and set(tasks)==set(screened), "scope mismatch")
    require(queue.get("queued")==queue.get("total")==len(tasks) and queue.get("remaining")==0 and triage.get("planned_cells")==len(tasks), "incomplete artifacts")
    out=[]
    seen=set()
    for cid, q in tasks.items():
        t=screened[cid]
        require(q.get("publication_authorized") is False and q.get("authoritative_source_review_required") is True and q.get("state")=="PENDING_FACT_AND_SCOPE_REVIEW" and q.get("external_ai_calls")==0, "unsafe queue")
        require(t.get("verified") is False and t.get("publication_authorized") is False and t.get("original_claim_supplied") is False, "unsafe triage")
        ident=q.get("task_id")
        require(isinstance(ident,str) and bool(ident) and ident not in seen and ident==t.get("task_id"), "task mismatch")
        seen.add(ident)
        require(q.get("province")==t.get("province") and q.get("topic")==t.get("topic"), "scope mismatch")
        score=q.get("score",0)
        require(type(score) in (int,float) and math.isfinite(score) and 0<=score<=1,"bad priority")
        state=t.get("state")
        require(state in ("INTRO_RELEVANCE_REVIEWED","NEEDS_ALTERNATIVE_OR_FULLTEXT"),"invalid source state")
        matched=t.get("matched_intro_pages")
        links=t.get("official_reference_leads")
        require(isinstance(matched,list) and all(type(p) is int and p>0 for p in matched) and len(matched)<=12,"bad page ids")
        require(isinstance(links,list) and len(links)<=144 and all(isinstance(u,str) and len(u)<=1000 for u in links),"bad lead list")
        require(bool(matched)==(state=="INTRO_RELEVANCE_REVIEWED"),"inconsistent match")
        # Carry only scoped, non-sensitive counts; URLs are never executed.
        data={"cell_id":cid,"research_task_id":ident,"state":state,"matched_pages":len(set(matched)),
              "official_reference_count":len(set(links)),"original_claim_supplied":False,
              "input_evidence_sha256":digest([q,t])}
        fingerprint=digest(data)
        first=digest([ident,fingerprint,STAGES[0]])
        second=digest([ident,fingerprint,STAGES[1]])
        out.extend([(first,STAGES[0],None,score,encode(data)),(second,STAGES[1],first,score,encode(data))])
        if feedback:
            from hdvia_research_feedback import scoped_input
            payload=scoped_input(q,t,data)
            third=digest([ident,digest(payload),STAGES[2]])
            out.append((third,STAGES[2],second,score,encode(payload)))
    return out

def validate_result(stage,result):
    common={"publication_authorized":False,"verified_facts":0,"external_ai_calls":0,"production_write":False}
    require(isinstance(result,dict) and all(type(result.get(k)) is type(v) and result[k]==v for k,v in common.items()),"unsafe result")
    if stage=="SOURCE_TRIAGE":
        require(set(result)==set(common)|{"outcome"} and result["outcome"] in ("SCOPE_LEAD_ONLY","ALTERNATIVE_REQUIRED"),"invalid triage output")
    elif stage=="REVIEW_PLAN":
        require(set(result)==set(common)|{"outcome","needs_original_claim","needs_authoritative_source"} and result["outcome"]=="MANUAL_OR_AUTHORIZED_FACT_REVIEW" and result["needs_original_claim"] is True and result["needs_authoritative_source"] is True,"invalid review output")
    elif stage=="RESEARCH_FEEDBACK":
        from hdvia_research_feedback import validate_feedback
        validate_feedback(result)
    else:
        raise ValueError("stage not allowed")
    return result

def validate_checkpoint_scope(stage, data, result):
    """Bind a valid output to its exact admitted task before durable commit.

    A structurally valid result from a different worker or cell is not a
    completion receipt for this task. No source or publication grant follows.
    """
    validate_result(stage,result)
    require(data.get("original_claim_supplied") is False,"not candidate-only")
    if stage=="SOURCE_TRIAGE":
        expected="SCOPE_LEAD_ONLY" if data["state"]=="INTRO_RELEVANCE_REVIEWED" else "ALTERNATIVE_REQUIRED"
        require(result["outcome"]==expected,"triage scope mismatch")
    elif stage=="RESEARCH_FEEDBACK":
        require(result["cell_id"]==data["cell_id"]
                and result["parent_task_id"]==data["research_task_id"]
                and all(p["domain"]==data["domain"] for p in result["followup_plans"]),
                "feedback checkpoint scope mismatch")
    return result


def execute(stage,data,parent=None):
    common={"publication_authorized":False,"verified_facts":0,"external_ai_calls":0,"production_write":False}
    require(data.get("original_claim_supplied") is False,"not candidate-only")
    if stage=="SOURCE_TRIAGE":
        outcome="SCOPE_LEAD_ONLY" if data["state"]=="INTRO_RELEVANCE_REVIEWED" else "ALTERNATIVE_REQUIRED"
        return validate_result(stage,{**common,"outcome":outcome})
    if stage=="REVIEW_PLAN":
        validate_result("SOURCE_TRIAGE",parent)
        return validate_result(stage,{**common,"outcome":"MANUAL_OR_AUTHORIZED_FACT_REVIEW","needs_original_claim":True,"needs_authoritative_source":True})
    if stage=="RESEARCH_FEEDBACK":
        validate_result("REVIEW_PLAN",parent)
        from hdvia_research_feedback import build_feedback
        return validate_result(stage,build_feedback(data))
    raise ValueError("stage not allowed")

class Ledger:
    def __init__(self,path):
        self._security_intake_failed=False
        self.db=sqlite3.connect(str(path),timeout=5,isolation_level=None)
        self.db.row_factory=sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS task(
            id TEXT PRIMARY KEY, stage TEXT NOT NULL, dependency TEXT REFERENCES task(id),
            priority REAL NOT NULL, payload TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'QUEUED', attempts INTEGER NOT NULL DEFAULT 0,
            lease_until REAL, token TEXT, result TEXT);
        CREATE TABLE IF NOT EXISTS control(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS event(seq INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT NOT NULL, kind TEXT NOT NULL, ts REAL NOT NULL);
        INSERT OR IGNORE INTO control VALUES('paused','0');
        CREATE TABLE IF NOT EXISTS security_alert_outbox(
            alert_id TEXT PRIMARY KEY, payload TEXT NOT NULL);
        INSERT OR IGNORE INTO control VALUES('security_latch','{"revision":0,"latched_components":[]}');
        INSERT OR IGNORE INTO control VALUES('security_intake_fault','0');
        """)
    def close(self):
        self.db.close()
    def seed(self,rows):
        require(isinstance(rows,list) and len(rows)<=MAX_CELLS*len(STAGES),"task cap exceeded")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            fingerprint=digest(rows)
            previous=self.db.execute("SELECT value FROM control WHERE key='input_fingerprint'").fetchone()
            # An empty initial intake is legitimate idle work, not a completed
            # batch. Leave the input identity unset for the first real intake.
            if not rows:
                require(previous is None and self.db.execute("SELECT count(*) FROM task").fetchone()[0]==0,
                        "empty input cannot replace an existing checkpoint")
                self.db.commit();return
            require(previous is None or previous[0]==fingerprint,"checkpoint input changed; separate reviewed checkpoint required")
            self.db.execute("INSERT OR IGNORE INTO control VALUES('input_fingerprint',?)",(fingerprint,))
            for row in rows:
                require(row[1] in STAGES,"unknown stage")
                self.db.execute("INSERT OR IGNORE INTO task(id,stage,dependency,priority,payload) VALUES(?,?,?,?,?)",row)
            require(self.db.execute("SELECT count(*) FROM task").fetchone()[0]==len(rows),"checkpoint mismatch")
            self.db.commit()
        except BaseException:
            self.db.rollback();raise
    def _security_state(self):
        from qa.incident_recovery_policy import security_latch
        row=self.db.execute("SELECT value FROM control WHERE key='security_latch'").fetchone()
        require(row is not None,"missing security state")
        prior=json.loads(row[0])
        return security_latch([],prior,now=0,stopped=False)["state"]

    def _stopped(self):
        row=self.db.execute("SELECT value FROM control WHERE key='paused'").fetchone()
        fault=self.db.execute("SELECT value FROM control WHERE key='security_intake_fault'").fetchone()
        return (self._security_intake_failed or fault is None or fault[0]!="0"
                or bool(self._security_state()["latched_components"]) or row is None or row[0]!="0")

    def pause(self,paused=True):
        require(type(paused) is bool,"invalid stop flag")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            fault=self.db.execute("SELECT value FROM control WHERE key='security_intake_fault'").fetchone()
            require(paused or (not self._security_intake_failed and fault is not None
                    and fault[0]=="0" and not self._security_state()["latched_components"]),
                    "independent security clearance required")
            self.db.execute("UPDATE control SET value=? WHERE key='paused'",("1" if paused else "0",))
            self.db.commit()
        except BaseException:
            self.db.rollback();raise

    def apply_security_signals(self,signals,*,now):
        """QA-only: atomically retain a security hold and minimal alert outbox.

        Only the external test supervisor supplies sanitized signals. This is
        not monitor authentication, production containment or alert delivery.
        No automatic unlock or external side effect is implemented.
        """
        from qa.incident_recovery_policy import security_latch
        self.db.execute("BEGIN IMMEDIATE")
        try:
            prior=self._security_state()
            report=security_latch(signals,prior,now=now,stopped=self._stopped())
            self.db.execute("UPDATE control SET value=? WHERE key='security_latch'",
                            (encode(report["state"]),))
            if report["hold_automation"]:
                self.db.execute("UPDATE control SET value='1' WHERE key='paused'")
            for alert in report["alert_requests"]:
                self.db.execute("INSERT INTO security_alert_outbox(alert_id,payload) VALUES(?,?)",
                                (alert["alert_id"],encode(alert)))
            self.db.commit()
            return {**report,"local_checkpoint_committed":True,
                    "alert_delivery_verified":False,"production_write":False}
        except BaseException:
            self._security_intake_failed=True
            self.db.rollback()
            # Best-effort durable fail-closed marker even when the outbox
            # transaction failed. If the entire database is unavailable the
            # independent supervisor must stop the worker; no local guarantee.
            try:
                self.db.execute("UPDATE control SET value='1' WHERE key='security_intake_fault'")
            except sqlite3.Error:
                pass
            raise
    def _event(self,ident,kind,now):
        self.db.execute("INSERT INTO event(task_id,kind,ts) VALUES(?,?,?)",(ident,kind,now))
    def claim(self,now):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if self._stopped() or os.getenv("HDVIA_AUTOMATION_STOP", "0") != "0":
                self.db.commit();return None
            expired=self.db.execute("SELECT id,attempts FROM task WHERE state='RUNNING' AND lease_until<=?",(now,)).fetchall()
            for row in expired:
                state="QUEUED" if row["attempts"]<MAX_ATTEMPTS else "FAILED"
                self.db.execute("UPDATE task SET state=?,token=NULL,lease_until=NULL WHERE id=?",(state,row["id"]))
                self._event(row["id"],"LEASE_EXPIRED_"+state,now)
            # Propagate a terminal dependency failure across the entire bounded
            # three-stage chain before selecting independent ready work.
            for _ in STAGES:
                blocked=self.db.execute("""UPDATE task SET state='BLOCKED' WHERE state='QUEUED'
                    AND dependency IN (SELECT id FROM task WHERE state IN ('FAILED','BLOCKED'))""").rowcount
                if not blocked:
                    break
            row=self.db.execute("""SELECT t.* FROM task t LEFT JOIN task p ON p.id=t.dependency
                WHERE t.state='QUEUED' AND t.attempts<? AND (t.dependency IS NULL OR p.state='DONE')
                ORDER BY t.priority DESC,t.stage DESC,t.id LIMIT 1""",(MAX_ATTEMPTS,)).fetchone()
            if row is None:
                self.db.commit();return None
            token=uuid.uuid4().hex
            self.db.execute("UPDATE task SET state='RUNNING',attempts=attempts+1,token=?,lease_until=? WHERE id=?",(token,now+LEASE_SECONDS,row["id"]))
            self._event(row["id"],"CLAIMED",now)
            parent=self.db.execute("SELECT result FROM task WHERE id=?",(row["dependency"],)).fetchone() if row["dependency"] else None
            self.db.commit()
            return {"id":row["id"],"stage":row["stage"],"payload":json.loads(row["payload"]),"token":token,"parent":json.loads(parent[0]) if parent else None}
        except BaseException:
            self.db.rollback();raise
    def finish(self,claim,result,now):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row=self.db.execute("SELECT * FROM task WHERE id=?",(claim["id"],)).fetchone()
            require(row and row["state"]=="RUNNING" and row["token"]==claim["token"] and row["lease_until"]>now,"stale lease")
            require(row["stage"]==claim["stage"],"stage mismatch")
            if self._stopped() or os.getenv("HDVIA_AUTOMATION_STOP", "0") != "0":
                state="QUEUED" if row["attempts"]<MAX_ATTEMPTS else "FAILED"
                self.db.execute("UPDATE task SET state=?,token=NULL,lease_until=NULL WHERE id=?",(state,row["id"]))
                self._event(row["id"],"PAUSED_"+state,now)
                self.db.commit();return False
            validate_checkpoint_scope(row["stage"],json.loads(row["payload"]),result)
            self.db.execute("UPDATE task SET state='DONE',result=?,token=NULL,lease_until=NULL WHERE id=?",(encode(result),row["id"]))
            self._event(row["id"],"CHECKPOINT_DONE",now)
            self.db.commit();return True
        except BaseException:
            self.db.rollback();raise
    def fail(self,claim,now):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row=self.db.execute("SELECT state,token,attempts,lease_until FROM task WHERE id=?",(claim["id"],)).fetchone()
            require(row and row["state"]=="RUNNING" and row["token"]==claim["token"]
                    and row["lease_until"]>now,"stale lease")
            state="FAILED" if row["attempts"]>=MAX_ATTEMPTS else "QUEUED"
            self.db.execute("UPDATE task SET state=?,token=NULL,lease_until=NULL WHERE id=?",(state,claim["id"]))
            self._event(claim["id"],"EXECUTION_"+state,now)
            self.db.commit()
        except BaseException:
            self.db.rollback();raise
    def _fail_if_current(self,claim,now):
        """A late result must not interrupt a cycle or mutate a newer lease."""
        try:
            self.fail(claim,now)
        except ValueError as error:
            if str(error)!="stale lease":
                raise
            # The current lease owner or the normal expiry sweep owns recovery.
            return False
        return True

    def stats(self):
        states={r[0]:r[1] for r in self.db.execute("SELECT state,count(*) FROM task GROUP BY state")}
        ready=self.db.execute("SELECT count(*) FROM task WHERE stage='REVIEW_PLAN' AND state='DONE'").fetchone()[0]
        feedback=self.db.execute("SELECT count(*) FROM task WHERE stage=\'RESEARCH_FEEDBACK\' AND state=\'DONE\'").fetchone()[0]
        return {"states":states,"review_plans":ready,"feedback_plans":feedback,"checkpointed":states.get("DONE",0),"claims":self.db.execute("SELECT count(*) FROM event WHERE kind='CLAIMED'").fetchone()[0],"verified_facts":0,"published_facts":0}
    def parallel_cycle(self,*,max_starts=100,max_seconds=60,workers=2):
        """Run only existing pure candidate-planning stages in bounded batches.

        Claims/checkpoint commits stay on the coordinator thread; workers
        never receive SQLite connections. The time budget limits new starts,
        not forced cancellation of an already running pure stage.
        """
        from concurrent.futures import ThreadPoolExecutor
        validate_resource_budget(max_starts, max_seconds, workers)
        before=self.stats()
        started=0
        batches=0
        peak_batch=0
        began=time.monotonic()
        deadline=began+max_seconds
        with ThreadPoolExecutor(max_workers=workers) as pool:
            while started<max_starts and time.monotonic()<deadline:
                batch=[]
                for _ in range(min(workers,max_starts-started)):
                    if os.getenv("HDVIA_AUTOMATION_STOP","0")!="0" or time.monotonic()>=deadline:
                        break
                    task=self.claim(time.time())
                    if task is None:
                        break
                    started+=1
                    batch.append((task,pool.submit(execute,task["stage"],task["payload"],task["parent"])))
                if not batch:
                    break
                batches+=1
                peak_batch=max(peak_batch,len(batch))
                # Deterministic serial checkpoint ordering; validate every result
                # and honor the existing lease/pause gate at finish.
                for task,future in batch:
                    try:
                        result=future.result()
                        self.finish(task,result,time.time())
                    except Exception:
                        self._fail_if_current(task,time.time())
        after=self.stats()
        return {"mode":"ISOLATED_PARALLEL_CANDIDATE_PLANNING","before":before,"after":after,
                "starts":started,"batches":batches,"peak_batch":peak_batch,"worker_cap":workers,
                "elapsed_ms":max(0,round((time.monotonic()-began)*1000)),
                "admission_time_budget_seconds":max_seconds,
                "timing_scope":"LOCAL_PLANNING_ONLY",
                "checkpoint_delta":after["checkpointed"]-before["checkpointed"],"external_ai_calls":0,
                "production_write":False,"formal_acceptance":"LOCKED"}

    def cycle(self,*,max_starts=100,max_seconds=60):
        validate_resource_budget(max_starts, max_seconds)
        before=self.stats()
        began=time.monotonic()
        started=0; deadline=began+max_seconds
        while started<max_starts and time.monotonic()<deadline:
            if os.getenv("HDVIA_AUTOMATION_STOP","0")!="0":
                break
            task=self.claim(time.time())
            if task is None:break
            started+=1
            try:
                result=execute(task["stage"],task["payload"],task["parent"])
                self.finish(task,result,time.time())
            except Exception:
                self._fail_if_current(task,time.time())
        after=self.stats()
        return {"mode":"ISOLATED_LOCAL_CONTROL_LOOP","before":before,"after":after,"starts":started,
                "elapsed_ms":max(0,round((time.monotonic()-began)*1000)),
                "admission_time_budget_seconds":max_seconds,
                "timing_scope":"LOCAL_PLANNING_ONLY",
                "checkpoint_delta":after["checkpointed"]-before["checkpointed"],"external_ai_calls":0,
                "production_write":False,"formal_acceptance":"LOCKED"}

def main():
    p=argparse.ArgumentParser()
    for key in ("queue","triage","checkpoint","output"):
        p.add_argument("--"+key,required=True,type=Path)
    p.add_argument("--max-starts",type=int,default=100)
    p.add_argument("--feedback",action="store_true")
    p.add_argument("--workers",type=int,choices=(1,2,3,4),default=1)
    args=p.parse_args()
    require(args.checkpoint.resolve()!=args.output.resolve(),"output must not overwrite checkpoint")
    args.checkpoint.parent.mkdir(parents=True,exist_ok=True)
    ledger=Ledger(args.checkpoint)
    try:
        ledger.seed(task_inputs(read_json(args.queue),read_json(args.triage),feedback=args.feedback))
        result=(ledger.cycle(max_starts=args.max_starts) if args.workers==1 else
                ledger.parallel_cycle(max_starts=args.max_starts,workers=args.workers))
    finally:ledger.close()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(encode(result))

if __name__=="__main__":main()
