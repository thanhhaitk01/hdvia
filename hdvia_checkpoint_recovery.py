"""Checkpoint export and restore validation for isolated HDVIA automation QA.

Uses SQLite online backup, explicit expected task identities and checksums.
This is a staging recovery exercise, not production database backup.
Only candidate-plan tasks are accepted; never execute SQL from artifacts.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
from hdvia_automation_control import task_inputs, read_json, digest, execute, encode, require, STAGES, MAX_ATTEMPTS

MAX_FILE_BYTES=32_000_000

def sha(path):
    require(path.is_file() and path.stat().st_size<=MAX_FILE_BYTES,"invalid checkpoint size")
    return hashlib.sha256(path.read_bytes()).hexdigest()

def verify(path,rows):
    require(path.is_file() and path.stat().st_size<=MAX_FILE_BYTES,"missing or oversized checkpoint")
    con=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    con.row_factory=sqlite3.Row
    try:
        require(con.execute("PRAGMA integrity_check").fetchall()[0][0]=="ok","database integrity failure")
        require(not con.execute("PRAGMA foreign_key_check").fetchall(),"foreign key failure")
        # A resumable task checkpoint is not a security recovery artifact.
        # Do not silently accept missing security metadata or a held worker.
        control=dict(con.execute("SELECT key,value FROM control").fetchall())
        require(control.get("paused")=="0" and control.get("security_intake_fault")=="0",
                "independent security review required")
        from qa.incident_recovery_policy import security_latch
        require("security_latch" in control,"missing security checkpoint")
        state=security_latch([],json.loads(control["security_latch"]),now=0,stopped=False)["state"]
        require(state=={"revision":0,"latched_components":[]},"security latch requires independent review")
        require(con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='security_alert_outbox'").fetchone() is not None,
                "missing security outbox")
        require(con.execute("SELECT COUNT(*) FROM security_alert_outbox").fetchone()[0]==0,
                "pending security alerts require independent review")
        # An idle genesis has no input fingerprint yet. A nonempty or
        # previously fingerprinted checkpoint must match exactly as before.
        require((not rows and "input_fingerprint" not in control)
                or (bool(rows) and control.get("input_fingerprint")==digest(rows)),
                "input fingerprint mismatch")
        expected={r[0]:r for r in rows}
        actual={r["id"]:r for r in con.execute("SELECT * FROM task")}
        require(set(expected)==set(actual),"task set mismatch")
        counts={}
        for ident,row in actual.items():
            require(tuple(row[k] for k in ("id","stage","dependency","priority","payload"))==expected[ident],"task content mismatch")
            state=row["state"];counts[state]=counts.get(state,0)+1
            require(state in {"QUEUED","DONE"},"snapshot is not a clean cycle boundary")
            require(row["token"] is None and row["lease_until"] is None,"active lease")
            require(type(row["attempts"]) is int and 0<=row["attempts"]<=MAX_ATTEMPTS,"attempt limit")
            if state=="DONE":
                parent=actual[row["dependency"]] if row["dependency"] else None
                require(parent is None or parent["state"]=="DONE","dependency not completed")
                prior=json.loads(parent["result"]) if parent else None
                result=execute(row["stage"],json.loads(row["payload"]),prior)
                require(row["result"]==encode(result),"result does not match deterministic scoped output")
                require(row["attempts"]>=1,"missing attempt")
            else:
                require(row["result"] is None,"queued task contains output")
        done=counts.get("DONE",0)
        event_counts=dict(con.execute("SELECT kind,count(*) FROM event GROUP BY kind").fetchall())
        require(event_counts.get("CHECKPOINT_DONE",0)==done,"completion event mismatch")
        require(event_counts.get("CLAIMED",0)==sum(r["attempts"] for r in actual.values()),"attempt event mismatch")
        # Validate receipts by task, not only by total count. A swapped or
        # orphaned event cannot certify another task's work.
        by_task={}
        for row in con.execute("SELECT task_id,kind,count(*) AS n FROM event GROUP BY task_id,kind"):
            require(row["task_id"] in actual,"orphan checkpoint event")
            by_task.setdefault(row["task_id"],{})[row["kind"]]=row["n"]
        for ident,row in actual.items():
            events=by_task.get(ident,{})
            require(events.get("CLAIMED",0)==row["attempts"],"task attempt event mismatch")
            require(events.get("CHECKPOINT_DONE",0)==int(row["state"]=="DONE"),
                    "task completion event mismatch")
        require(con.execute("SELECT COUNT(*) FROM (SELECT task_id FROM event WHERE kind='CHECKPOINT_DONE' GROUP BY task_id HAVING count(*)<>1)").fetchone()[0]==0,"duplicate completion")
        return {"input_fingerprint":digest(rows),"total_steps":len(rows),"states":counts,"checkpointed":done,"claims":event_counts.get("CLAIMED",0),"production_write":False,"formal_acceptance":"LOCKED","snapshot_security_clear":True,
                "current_independent_security_verified":False,"resume_authorized":False}
    finally:
        con.close()

def export_checkpoint(source,destination,rows):
    require(source.resolve()!=destination.resolve() and not destination.exists(),"backup destination must be new")
    verify(source,rows)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True) as src, sqlite3.connect(str(destination)) as dst:
        src.backup(dst)
    result=verify(destination,rows)
    return {**result,"sha256":sha(destination)}

def restore_check(path,manifest,rows):
    require(manifest.get("sha256")==sha(path),"checksum mismatch")
    actual=verify(path,rows)
    require({k:v for k,v in manifest.items() if k!="sha256"}==actual,"snapshot metadata mismatch")
    return actual

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["export","verify"])
    for name in ("queue","triage","checkpoint","manifest"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--backup",type=Path)
    a=p.parse_args()
    rows=task_inputs(read_json(a.queue),read_json(a.triage),feedback=True)
    if a.mode=="export":
        require(a.backup is not None,"backup required")
        require(a.manifest.resolve() not in {a.checkpoint.resolve(),a.backup.resolve(),a.queue.resolve(),a.triage.resolve()},"unsafe output")
        result=export_checkpoint(a.checkpoint,a.backup,rows)
        a.manifest.write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    else:
        result=restore_check(a.checkpoint,read_json(a.manifest),rows)
    print(encode(result))

if __name__=="__main__":main()
