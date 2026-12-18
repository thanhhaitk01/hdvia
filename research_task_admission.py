"""Bounded task admission and same-host execution exclusion.

No permission changes, provider access, concurrency across different tasks,
or exactly-once external effect claim. Shared QA uses the existing database
guard, not this local guard.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from itertools import islice
from pathlib import Path
from hashlib import sha256
import fcntl
import os

# Per-cycle limits, not a distributed monetary budget. Retain distinct scan
# and execution limits so held work cannot exhaust execution capacity.
MAX_RESEARCH_STARTS = 100
MAX_SOURCES_PER_TASK = 10
MAX_FOLLOWUP_HANDOFF = 1000
_STOP_CHECKS = ContextVar("hdvia_research_stop_checks", default=())


def validate_cycle_limits(max_tasks, source_limit, followup_limit):
    for value, maximum in ((max_tasks, MAX_RESEARCH_STARTS),
                           (source_limit, MAX_SOURCES_PER_TASK),
                           (followup_limit, MAX_FOLLOWUP_HANDOFF)):
        if type(value) is not int or not 1 <= value <= maximum:
            raise ValueError("Invalid bounded research cycle limit")
    return max_tasks, max(300, max_tasks)


def research_stopped():
    return (os.environ.get("HDVIA_AUTOMATION_STOP", "0") != "0"
            or any(check() for check in _STOP_CHECKS.get()))


@contextmanager
def research_stop_guard(check):
    """Add a stop condition without overriding enclosing conditions."""
    token = _STOP_CHECKS.set((*_STOP_CHECKS.get(), check))
    try:
        yield
    finally:
        _STOP_CHECKS.reset(token)


from research_brain import task_identity


def admission(tasks, scan_cap):
    """Keep first exact replay; hold all variants of a conflicting task ID.

    Compare full input except creation timestamp. Materialize only the
    existing bounded scan window, before any provider calls or mutations.
    """
    unique={}
    blocked=set()
    duplicates=0
    for task in islice(tasks,scan_cap):
        if not isinstance(task,dict):
            raise ValueError("Invalid research task")
        # Snapshot nested input before a generator/caller can reuse a row.
        task=deepcopy(task)
        key=task.get("task_id") or task_identity(task)
        if not isinstance(key,str) or not key:
            raise ValueError("Invalid research task ID")
        signature={k:v for k,v in task.items() if k!="created_at"}
        if key in unique:
            if unique[key][0]==signature:
                duplicates+=1
            else:
                blocked.add(key)
        else:
            unique[key]=(signature,task)
    return [dict(task) for key,(_,task) in unique.items() if key not in blocked],duplicates,len(blocked)


@contextmanager
def local_execution_guard(root,task_id):
    """Exclude simultaneous attempts of one ID on the same shared filesystem.

    Lock files are deliberately retained: unlinking a locked inode could allow
    a second process to acquire a new inode. No distributed lease or cooldown.
    """
    if not isinstance(task_id,str) or not task_id:
        raise ValueError("Invalid research task ID")
    directory=Path(root)/"data"/"warehouse"/"research_task_locks"
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/(sha256(task_id.encode("utf-8")).hexdigest()+".lock")
    with path.open("a+b") as stream:
        try:
            fcntl.flock(stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(stream.fileno(),fcntl.LOCK_UN)


def confirmed_followups(planned, saved):
    """Confirm the exact durable child handoff before acknowledging a parent.

    A partial persistence is recoverable by replay, not a completed handoff.
    The saved revision may carry additional state but must preserve identity
    and must not grant permissions that the plan did not have.
    """
    from knowledge_ledger import LedgerUnavailable
    from research_brain import CLAIM_QUALIFIER_FIELDS
    fields=("entity_id","candidate_id","domain","question","question_id",
            "topic_id","related_entity_id","parent_task_id","national_scope_id",
            "required_claim_scopes",*CLAIM_QUALIFIER_FIELDS)
    permissions=("execution_authorized","source_read_authorized",
                 "curator_approved_for_publication","publication_authorized")
    def indexed(rows):
        result={}
        for row in rows:
            if not isinstance(row,dict):
                raise LedgerUnavailable("Invalid child handoff")
            tid=row.get("task_id")
            if not isinstance(tid,str) or not tid or tid in result:
                raise LedgerUnavailable("Invalid child handoff identity")
            result[tid]=row
        return result
    expected=indexed(planned)
    actual=indexed(saved)
    if set(expected)!=set(actual):
        raise LedgerUnavailable("Incomplete durable child handoff")
    for tid,task in expected.items():
        retained=actual[tid]
        if (any(retained.get(k)!=task.get(k) for k in fields)
                or any(retained.get(k) is True and task.get(k) is not True for k in permissions)
                or (task.get("review_only") is True and retained.get("review_only") is not True)
                or (task.get("publication_policy")=="REVIEW_REQUIRED"
                    and retained.get("publication_policy")!="REVIEW_REQUIRED")):
            raise LedgerUnavailable("Child handoff scope or authority changed")
    return [actual[tid] for tid in expected]


MAX_PENDING_DISPATCHES = 100


def validate_dispatch_limit(limit):
    if type(limit) is not int or not 1 <= limit <= MAX_PENDING_DISPATCHES:
        raise ValueError("Invalid dispatch high-water limit")


def shared_dispatch_pressure(store, sync_engine, *, limit, replay_allowed):
    """One bounded high-water probe and at most one replay per cycle.

    Counts are lower bounds, not a distributed reservation or monetary
    budget. Replay consumes only retained events, never grants new source
    access. Unresolved ordering or unavailable storage must defer new starts.
    The caller owns the task guard and checks the automation stop again.
    """
    from knowledge_ledger import LedgerUnavailable
    validate_dispatch_limit(limit)
    pending = len(store.pending_knowledge_events(limit=limit))
    drained = 0
    replayed = False
    if pending >= limit and replay_allowed and not research_stopped():
        # Reuse the actual existing consumer; it validates event identity,
        # current revision and receipts before committing any dispatch.
        outcome = sync_engine.sync()
        drained = outcome.get("processed")
        if (outcome.get("ok") is not True or outcome.get("shared") is not True
                or type(drained) is not int or not 0 <= drained <= MAX_PENDING_DISPATCHES):
            raise LedgerUnavailable("Shared dispatch replay could not be confirmed")
        replayed = True
        pending = len(store.pending_knowledge_events(limit=limit))
    return {"state":"DEFER_PENDING_DISPATCH" if pending >= limit else "BELOW_HIGH_WATER",
            "pending_at_least":pending,"high_water":limit,"replayed":replayed,
            "processed":drained,"additional_external_calls":0,
            "publication_authorized":False}
