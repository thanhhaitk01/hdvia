"""Read-only observer for the disposable clean-foundation research batch.

No worker object, write calls, source access or authority to release holds.
The same database role is used in CI; independent production identity is
not established. The entry point in clean_foundation_research checks scope.
"""
import hashlib
import json
import re

RECEIPT_KEY="foundation:retained-research-receipt"

def prepared_close_key(start_revision):
    if type(start_revision) is not int or start_revision<1:
        raise ValueError("Exact batch start revision required")
    return "foundation:prepared-batch-close:"+str(start_revision)


def inspect_prepared_close(ledger,sha,*,start_revision):
    """Read and validate a durable proposed close without treating it as committed."""
    prepared_close_key(start_revision)
    result=inspect_snapshot(ledger,sha,_prepared_start_revision=start_revision)
    states={
        "BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED":"PREPARED_FULL_REVIEW_REQUIRED",
        "HOLD_PARTIAL_BATCH":"PREPARED_PARTIAL_REVIEW_REQUIRED",
        "HOLD_STOPPED_BATCH":"PREPARED_STOPPED_REVIEW_REQUIRED",
        "HOLD_NO_EXECUTION":"PREPARED_NO_EXECUTION_REVIEW_REQUIRED",
    }
    return {**result,"state":states.get(result["state"],result["state"]),
            "prepared_only":True,"start_revision":start_revision}


def archived_review_key(receipt_revision):
    if type(receipt_revision) is not int or not 2<=receipt_revision<=2147483647:
        raise ValueError("Exact closed receipt revision required")
    return "foundation:archived-review:"+str(receipt_revision)


def archived_review_payload(revision,data):
    """Pointer to the immutable batch history; do not copy candidate text."""
    archived_review_key(revision)
    digest=hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),
                                     ensure_ascii=False).encode("utf8")).hexdigest()
    return {"receipt_revision":revision,"receipt_sha256":digest,
            "target_sha":data["target_sha"],"epoch":data["epoch"],
            "state":"EDITORIAL_REVIEW_REQUIRED","publication_authorized":False,
            "execution_authorized":False,"release_authorized":False}


def inspect_archived_batch(ledger,sha,*,receipt_revision,require_limited_role=False,
                           expected_login=None,expected_epoch=None):
    """Read a prior batch after the current dispatch pointer has advanced."""
    archived_review_key(receipt_revision)
    return inspect_snapshot(ledger,sha,require_limited_role=require_limited_role,
        expected_login=expected_login,expected_epoch=expected_epoch,
        _archived_revision=receipt_revision)


def list_archived_reviews(ledger,sha,*,after_revision=0,limit=20,
                          require_limited_role=False,expected_login=None,expected_epoch=None):
    """Bounded discovery including corrupt pointers (which require inspection).

    A listed revision is not an accepted receipt. The exact archived batch
    and all completed outcomes must be checked in a separate read snapshot.
    """
    if (not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{40}",sha)
            or type(after_revision) is not int or not 0<=after_revision<=2147483647
            or type(limit) is not int or not 1<=limit<=100):
        raise ValueError("Exact commit and bounded review cursor required")
    def report(state,revisions=(),more=False):
        return {"state":state,"target_sha":sha,"revisions":list(revisions),
                "has_more":more,"next_cursor":revisions[-1] if revisions else after_revision,
                "independent_monitor_verified":False,"execution_authorized":False,
                "publication_authorized":False,"release_authorized":False}
    with ledger._connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        ledger._timeouts(conn)
        if expected_login is not None and (not require_limited_role or
                conn.execute("SELECT current_user,session_user").fetchone()!=(expected_login,expected_login)):
            return report("HOLD_MONITOR_IDENTITY")
        if require_limited_role and not monitor_permissions(conn)["monitor_permissions_pass"]:
            return report("HOLD_MONITOR_PRIVILEGES")
        version=conn.execute("SELECT epoch,generation,ready FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()
        if version is None or version[1:]!=(1,True) or (expected_epoch is not None and version[0]!=expected_epoch):
            return report("HOLD_FOUNDATION_EPOCH")
        rows=conn.execute("""
            SELECT DISTINCT split_part(task_key,':',3)::bigint AS receipt_revision
            FROM hdvia_knowledge.task_checkpoint_revision
            WHERE task_key ~ '^foundation:archived-review:[1-9][0-9]{0,9}$'
              AND CASE WHEN task_key ~ '^foundation:archived-review:[1-9][0-9]{0,9}$'
                       THEN split_part(task_key,':',3)::bigint > %s
                         AND split_part(task_key,':',3)::bigint <= 2147483647
                       ELSE FALSE END
            ORDER BY receipt_revision LIMIT %s
        """,(after_revision,limit+1)).fetchall()
    revisions=[r[0] for r in rows]
    return report("ARCHIVED_REVIEWS_REQUIRE_INSPECTION",revisions[:limit],len(revisions)>limit)


def monitor_permissions(conn):
    """Effective database privileges, separate from a worker's grants.

    A monitor can see the version and receipts but cannot append claims or
    checkpoints, mutate tables, create schema objects, or assume a privileged
    role through membership. This is a role check, not live clearance.
    """
    row=conn.execute("""
        SELECT NOT EXISTS (
                 SELECT 1 FROM pg_roles r
                 WHERE pg_has_role(current_user,r.oid,'MEMBER')
                   AND (r.rolsuper OR r.rolcreaterole OR r.rolcreatedb OR r.rolbypassrls)),
               has_schema_privilege(current_user,'hdvia_knowledge','USAGE'),
               has_table_privilege(current_user,'hdvia_knowledge.ledger_version','SELECT')
                 AND has_table_privilege(current_user,'hdvia_knowledge.task_checkpoint_revision','SELECT'),
               NOT has_function_privilege(current_user,
                    'hdvia_knowledge.append_task_checkpoint(text,integer,jsonb)','EXECUTE'),
               NOT has_function_privilege(current_user,
                    'hdvia_knowledge.append_revision(text,integer,jsonb)','EXECUTE'),
               NOT EXISTS (
                 SELECT 1 FROM (VALUES
                   ('hdvia_knowledge.claim_revision'),
                   ('hdvia_knowledge.task_checkpoint_revision'),
                   ('hdvia_knowledge.ledger_version')
                 ) AS tables(rel)
                 CROSS JOIN (VALUES ('INSERT'),('UPDATE'),('DELETE'),('TRUNCATE')) AS grants(priv)
                 WHERE has_table_privilege(current_user,tables.rel,grants.priv)
               ),
               NOT has_schema_privilege(current_user,'hdvia_knowledge','CREATE')
    """).fetchone()
    names=("limited_role","schema_usage","receipt_read","checkpoint_append_denied",
           "claim_append_denied","direct_mutation_denied","schema_create_denied")
    if row is None or len(row)!=len(names):
        raise RuntimeError("Monitor privilege inspection unavailable")
    report=dict(zip(names,(v is True for v in row)))
    return {**report,"monitor_permissions_pass":all(report.values())}


def inspect_snapshot(ledger,sha,*,require_limited_role=False,expected_login=None,
                     expected_epoch=None,_prepared_start_revision=None,_archived_revision=None):
    if not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{40}",sha):
        raise ValueError("Exact commit required")
    def report(state,revision=0,confirmed=0):
        return {"state":state,"revision":revision,"confirmed_completions":confirmed,
                "independent_monitor_verified":False,"runtime_accepted":False,
                "release_authorized":False,"execution_authorized":False}
    with ledger._connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        ledger._timeouts(conn)
        if expected_login is not None:
            if (not require_limited_role
                    or conn.execute("SELECT current_user,session_user").fetchone()
                       !=(expected_login,expected_login)):
                return report("HOLD_MONITOR_IDENTITY")
        if require_limited_role and not monitor_permissions(conn)["monitor_permissions_pass"]:
            return report("HOLD_MONITOR_PRIVILEGES")
        version=conn.execute(
            "SELECT epoch,generation,ready FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()
        if (version is None or version[1:]!=(1,True)
                or (expected_epoch is not None and version[0]!=expected_epoch)):
            return report("HOLD_FOUNDATION_EPOCH")
        def current(key,revision=None):
            if revision is None:
                return conn.execute(
                    "SELECT revision,payload FROM hdvia_knowledge.task_checkpoint_revision "
                    "WHERE task_key=%s ORDER BY revision DESC LIMIT 1",(key,)).fetchone()
            return conn.execute(
                "SELECT revision,payload FROM hdvia_knowledge.task_checkpoint_revision "
                "WHERE task_key=%s AND revision=%s",(key,revision)).fetchone()
        row=current(RECEIPT_KEY)
        if _archived_revision is not None:
            if _prepared_start_revision is not None:
                raise ValueError("Conflicting receipt inspection modes")
            saved=current(archived_review_key(_archived_revision))
            historical=current(RECEIPT_KEY,_archived_revision)
            if (row is None or row[0]<_archived_revision or historical is None
                    or not isinstance(historical[1],dict) or saved is None or saved[0]!=1
                    or historical[1].get("state")!="REVIEW_REQUIRED"
                    or not historical[1].get("completions")
                    or historical[1].get("target_sha")!=sha
                    or historical[1].get("epoch")!=str(version[0])
                    or saved[1]!=archived_review_payload(_archived_revision,historical[1])):
                return report("HOLD_INVALID_ARCHIVED_REVIEW",_archived_revision)
            row=historical
        if _prepared_start_revision is not None:
            if (row is None or row[0]!=_prepared_start_revision
                    or not isinstance(row[1],dict) or row[1].get("state")!="STARTED"):
                return report("HOLD_RECOVERY_REVISION_MISMATCH")
            staged=current(prepared_close_key(_prepared_start_revision))
            if (staged is None or staged[0]!=1 or not isinstance(staged[1],dict)
                    or set(staged[1])!={"start_revision","close"}
                    or type(staged[1]["start_revision"]) is not int
                    or staged[1]["start_revision"]!=_prepared_start_revision
                    or not isinstance(staged[1]["close"],dict)
                    or staged[1]["close"].get("state")!="REVIEW_REQUIRED"
                    or staged[1]["close"].get("disposition") not in
                       ("FULL","PARTIAL","STOPPED","NO_EXECUTION")):
                return report("HOLD_INVALID_PREPARED_CLOSE",row[0])
            # Reuse *all* normal receipt checks on the prospective revision.
            # current(RECEIPT_KEY,rev-1) still reads the durable start.
            row=(_prepared_start_revision+1,staged[1]["close"])
        if row is None:
            return report("NO_BATCH_RECEIPT")
        rev,data=row
        def held(state="HOLD_INVALID_BATCH_RECEIPT"):
            return report(state,rev)
        if not isinstance(data,dict):
            return held()
        if data.get("target_sha")!=sha or data.get("epoch")!=str(version[0]):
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
        scope_fields=("target_sha","epoch","selected","baseline","publication_authorized")
        # A recovered closed empty batch keeps both its original start and
        # its original closing receipt. Never overwrite or skip either.
        if "recovered_closed_revision" in data:
            if (data.get("disposition") not in {"RECOVERED_UNSTARTED","RECOVERED_PARTIAL","RECOVERED_STOPPED_FULL"}
                    or type(data["recovered_closed_revision"]) is not int
                    or data["recovered_closed_revision"]!=rev-1 or rev<3
                    or prior is None or not isinstance(prior[1],dict)
                    or prior[1].get("state")!="REVIEW_REQUIRED"
                    or any(prior[1].get(k)!=data.get(k) for k in scope_fields)):
                return held("HOLD_RECOVERY_ORIGIN_MISMATCH")
            origin=prior[1]
            if data["disposition"]=="RECOVERED_UNSTARTED":
                if (origin.get("disposition") not in {"NO_EXECUTION","STOPPED"}
                        or origin.get("completions")!=[] or origin.get("review_inputs")!=[]):
                    return held("HOLD_RECOVERY_ORIGIN_MISMATCH")
            elif (origin.get("disposition") not in ({"STOPPED"} if data["disposition"]=="RECOVERED_STOPPED_FULL" else {"PARTIAL","STOPPED"})
                    or origin.get("completions")!=data.get("completions")
                    or origin.get("review_inputs")!=data.get("review_inputs")):
                return held("HOLD_RECOVERY_ORIGIN_MISMATCH")
            prior=current(RECEIPT_KEY,rev-2)
        if (prior is None or not isinstance(prior[1],dict)
                or prior[1].get("state")!="STARTED"
                or any(prior[1].get(k)!=data.get(k) for k in scope_fields)):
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
            # A repeated unchanged completion may be legitimate, but is
            # not new completion evidence for this batch. Require review
            # rather than allowing an old outcome to clear a new attempt.
            if receipt[0]!=baseline[tid][completion]+1:
                return held("HOLD_COMPLETION_REVISION_NOT_ADVANCED")
        for tid,(completion,attempt) in keys.items():
            # Only completed candidates are queued. An untouched task in a
            # recovered partial batch may have legitimately run in a later
            # batch; it must not invalidate the old completed candidate.
            # The immutable queue pointer was retained while all selected
            # task baselines were still checked by the normal observer.
            if _archived_revision is not None and tid not in seen:
                continue
            before=baseline[tid]
            taskkey="research-task:"+hashlib.sha256(tid.encode("utf8")).hexdigest()
            taskrow=current(taskkey)
            if (taskrow is None or taskrow[0]!=before[taskkey]
                    or not isinstance(taskrow[1],dict)
                    or taskrow[1].get("task_id")!=tid):
                return held("HOLD_TASK_RECEIPT_CHANGED")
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
        # Verify per-completion review inputs in the same snapshot. The
        # receipt cannot certify answer quality or authorize publication.
        inputs=data.get("review_inputs")
        if not isinstance(inputs,list) or len(inputs)!=len(seen):
            return held("HOLD_REVIEW_INPUTS_MISSING")
        by_task={item["task_id"]:item for item in completed}
        reviewed=set()
        for item in inputs:
            if (not isinstance(item,dict) or set(item)!={"task_id","completion_id",
                      "record_id","memory_id","evidence_ids","quality_state"}
                    or not isinstance(item.get("task_id"),str)
                    or item["task_id"] not in seen or item["task_id"] in reviewed):
                return held("HOLD_INVALID_REVIEW_INPUTS")
            tid=item["task_id"]
            reviewed.add(tid)
            if any(item[k]!=by_task[tid][k] for k in ("completion_id","record_id")):
                return held("HOLD_REVIEW_IDENTITY_MISMATCH")
            completion=current(keys[tid][0])[1]
            if (completion.get("quality_state")!=item["quality_state"]
                    or completion.get("quality_gap_closed") is not False
                    or item["quality_state"] not in {"WAITING_CURATOR","EVIDENCE_INCOMPLETE",
                                                    "WAITING_PUBLICATION"}):
                return held("HOLD_REVIEW_QUALITY_STATE")
            mid=item["memory_id"]
            if not isinstance(mid,str) or not re.fullmatch(r"rm:[0-9a-f]{24}",mid):
                return held("HOLD_LEARNING_RECEIPT_MISSING")
            memory=current("research-memory:"+mid)
            if (memory is None or memory[0]!=1 or not isinstance(memory[1],dict)
                    or memory[1].get("memory_id")!=mid
                    or memory[1].get("entity")!=completion.get("entity_id")
                    or any(memory[1].get(k)!=completion.get(k)
                           for k in ("question","domain","topic_id","related_entity_id",
                                     "question_id","parent_task_id","decision"))):
                return held("HOLD_LEARNING_RECEIPT_CHANGED")
            evidence_ids=item["evidence_ids"]
            if (not isinstance(evidence_ids,list) or len(evidence_ids)>100
                    or any(not isinstance(eid,str) or not re.fullmatch(r"evc:[0-9a-f]{28}",eid)
                           for eid in evidence_ids)
                    or len(set(evidence_ids))!=len(evidence_ids)):
                return held("HOLD_INVALID_EVIDENCE_IDS")
            for eid in evidence_ids:
                row=current("evidence:"+eid)
                if (row is None or row[0]!=1 or not isinstance(row[1],dict)
                        or row[1].get("evidence_id")!=eid
                        or row[1].get("publication_status")!="NOT_PUBLISHED"
                        or any(row[1].get(k)!=completion.get(k)
                               for k in ("entity_id","question","domain","topic_id","related_entity_id"))):
                    return held("HOLD_CANDIDATE_EVIDENCE_CHANGED")
        disposition=data.get("disposition")
        if disposition=="RECOVERED_UNSTARTED":
            if seen or data.get("recovery")!="NO_NEW_DURABLE_ATTEMPT_OR_COMPLETION":
                return held("HOLD_INVALID_BATCH_DISPOSITION")
        elif disposition=="RECOVERED_PARTIAL":
            if (not 0<len(seen)<len(selected)
                    or "recovered_closed_revision" not in data
                    or data.get("recovery")!="EXACT_COMPLETED_AND_UNSTARTED_TASKS"):
                return held("HOLD_INVALID_BATCH_DISPOSITION")
        elif disposition=="RECOVERED_STOPPED_FULL":
            if (len(seen)!=len(selected) or "recovered_closed_revision" not in data
                    or data.get("recovery")!="EXACT_ALL_COMPLETED_WHILE_STOPPED"):
                return held("HOLD_INVALID_BATCH_DISPOSITION")
        elif disposition=="STOPPED":
            return report("HOLD_STOPPED_BATCH",rev,len(seen))
        elif disposition=="NO_EXECUTION" and not seen:
            return held("HOLD_NO_EXECUTION")
        elif disposition=="PARTIAL" and 0<len(seen)<len(selected):
            return report("HOLD_PARTIAL_BATCH",rev,len(seen))
        elif disposition!="FULL" or len(seen)!=len(selected):
            return held("HOLD_INVALID_BATCH_DISPOSITION")
        if _archived_revision is not None:
            if not seen:
                return held("HOLD_INVALID_ARCHIVED_REVIEW")
            return {**report("ARCHIVED_EDITORIAL_REVIEW_REQUIRED",rev,len(seen)),
                    "review_inputs":inputs,"publication_authorized":False,
                    "receipt_sha256":archived_review_payload(rev,data)["receipt_sha256"],
                    "task_revisions":{tid:baseline[tid]["research-task:"+hashlib.sha256(tid.encode("utf8")).hexdigest()] for tid in seen},
                    "editorial_review_required":True}
        return report("BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED",rev,len(seen))
