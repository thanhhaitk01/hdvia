"""Read-only observer for the disposable clean-foundation research batch.

No worker object, write calls, source access or authority to release holds.
The same database role is used in CI; independent production identity is
not established. The entry point in clean_foundation_research checks scope.
"""
import hashlib
import re

RECEIPT_KEY="foundation:retained-research-receipt"

def inspect_snapshot(ledger,sha):
    if not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{40}",sha):
        raise ValueError("Exact commit required")
    def report(state,revision=0,confirmed=0):
        return {"state":state,"revision":revision,"confirmed_completions":confirmed,
                "independent_monitor_verified":False,"runtime_accepted":False,
                "release_authorized":False,"execution_authorized":False}
    with ledger._connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        ledger._timeouts(conn)
        def current(key,revision=None):
            if revision is None:
                return conn.execute(
                    "SELECT revision,payload FROM hdvia_knowledge.task_checkpoint_revision "
                    "WHERE task_key=%s ORDER BY revision DESC LIMIT 1",(key,)).fetchone()
            return conn.execute(
                "SELECT revision,payload FROM hdvia_knowledge.task_checkpoint_revision "
                "WHERE task_key=%s AND revision=%s",(key,revision)).fetchone()
        row=current(RECEIPT_KEY)
        if row is None:
            return report("NO_BATCH_RECEIPT")
        rev,data=row
        def held(state="HOLD_INVALID_BATCH_RECEIPT"):
            return report(state,rev)
        if not isinstance(data,dict):
            return held()
        if data.get("target_sha")!=sha:
            return held("HOLD_RECEIPT_REVISION_MISMATCH")
        selected=data.get("selected")
        baseline=data.get("baseline")
        if (not isinstance(selected,list) or not 1<=len(selected)<=4
                or not all(isinstance(t,str) and 0<len(t)<=200 for t in selected)
                or len(set(selected))!=len(selected)
                or not isinstance(baseline,dict) or set(baseline)!=set(selected)
                or data.get("publication_authorized") is not False):
            return held()
        keys={}
        for tid in selected:
            before=baseline[tid]
            taskkey="research-task:"+hashlib.sha256(tid.encode("utf8")).hexdigest()
            if not isinstance(before,dict) or len(before)!=3 or any(
                    type(v) is not int or v<0 for v in before.values()):
                return held()
            claims=[k for k in before if re.fullmatch(r"completion:rc:[0-9a-f]{24}",k)]
            if len(claims)!=1:
                return held()
            completion=claims[0]
            attempt="research-attempt:"+completion.removeprefix("completion:")
            if set(before)!={taskkey,completion,attempt} or before[taskkey]<1:
                return held()
            keys[tid]=(completion,attempt)
        if data.get("state")=="STARTED":
            return held("HOLD_INTERRUPTED_BATCH_REVIEW")
        completed=data.get("completions")
        if (data.get("state")!="REVIEW_REQUIRED" or not isinstance(completed,list)
                or len(completed)>len(selected) or rev<2):
            return held()
        prior=current(RECEIPT_KEY,rev-1)
        if (prior is None or not isinstance(prior[1],dict)
                or prior[1].get("state")!="STARTED"
                or any(prior[1].get(k)!=data.get(k) for k in
                       ("target_sha","selected","baseline","publication_authorized"))):
            return held("HOLD_BATCH_START_RECEIPT_MISMATCH")
        seen=set()
        for item in completed:
            if (not isinstance(item,dict) or set(item)!={"task_id","completion_id","record_id"}
                    or any(not isinstance(v,str) or not v for v in item.values())
                    or item["task_id"] not in keys or item["task_id"] in seen
                    or not re.fullmatch(r"rcr:[0-9a-f]{24}",item["record_id"])):
                return held()
            tid=item["task_id"]
            seen.add(tid)
            completion,attempt=keys[tid]
            if completion!="completion:"+item["completion_id"]:
                return held()
            receipt=current(completion)
            if (receipt is None or not isinstance(receipt[1],dict)
                    or any(receipt[1].get(k)!=v for k,v in item.items())):
                return held("HOLD_COMPLETION_RECEIPT_CHANGED")
        for tid,(completion,attempt) in keys.items():
            before=baseline[tid]
            started=current(attempt)
            attempt_rev=started[0] if started else 0
            if tid in seen:
                if (attempt_rev!=before[attempt]+1 or not isinstance(started[1],dict)
                        or started[1].get("attempt_key")!=attempt
                        or started[1].get("attempt_number")!=attempt_rev
                        or started[1].get("status")!="STARTED_NOT_COMPLETED"):
                    return held("HOLD_ATTEMPT_RECEIPT_CHANGED")
            else:
                outcome=current(completion)
                if attempt_rev!=before[attempt] or (outcome[0] if outcome else 0)!=before[completion]:
                    return held("HOLD_UNRECONCILED_ATTEMPT")
        return report("BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED",rev,len(seen))
