"""Exact-revision, read-only QA transport for the real answer synthesizer.

No authorization change or durable selection write. The caller must confirm
the frozen ledger and every dispatch after the offline answer completes.
"""
from contextvars import ContextVar
from contextlib import contextmanager
import os

_scope = ContextVar("hdvia_manual_frozen_answer_scope", default=None)
_clean_scope = ContextVar("hdvia_clean_frozen_answer_scope", default=None)


def dispatch_snapshot(store, claims):
    from knowledge_claims import has_public_evidence
    from knowledge_event_bus import KnowledgeEventBus
    keys = sorted({"knowledge-dispatch:"+KnowledgeEventBus.identity("KNOWLEDGE_VERIFIED",row)
                   for row in claims.values() if has_public_evidence(row)})
    rows = {}
    for start in range(0,len(keys),5000):
        rows.update(store.current_many(keys[start:start+5000]))
    return rows


@contextmanager
def manual_scope(sha, claims, dispatches):
    from qa.preview_unified_cycle import require_scope
    require_scope(os.environ,sha)
    if (os.environ.get("HDVIA_BETA3_COGNITION_PREVIEW","0")!="0"
            or os.environ.get("HDVIA_PREVIEW_TYPED_SEED","0")!="0"
            or any(os.environ.get(k) for k in ("VERCEL","DATABASE_URL","POSTGRES_URL",
                "NEON_DATABASE_URL","NEON_POSTGRES_URL"))
            or os.environ.get("HDVIA_PRODUCTION_LEDGER_READ","0")!="0"):
        raise RuntimeError("Manual answer review must use only approved isolated data")
    token = _scope.set((sha, claims, dispatches))
    try:
        yield
    finally:
        _scope.reset(token)


def manual_review_enabled():
    state = _scope.get()
    if state is None or os.environ.get("VERCEL_ENV")!="qa":
        return False
    from qa.preview_unified_cycle import require_scope
    from knowledge_layer import _request_ledger
    require_scope(os.environ,state[0])
    view = _request_ledger.get()
    return bool(view and isinstance(view[0],tuple) and view[0][0] is None)


def frozen_selection(entity_id, topic_id, revisions):
    clean=_clean_scope.get()
    if clean is not None:
        if not clean_review_enabled():
            return False
        _,claims,dispatches,_=clean
    else:
        if _scope.get() is None:
            return None
        if not manual_review_enabled():
            return False
        _,claims,dispatches = _scope.get()
    from knowledge_claims import has_public_evidence
    from knowledge_event_bus import KnowledgeEventBus
    for ref in revisions:
        kid,rev=ref.get("knowledge_id"),ref.get("revision")
        if not isinstance(kid,str) or type(rev) is not int or rev<1:
            return False
        row=claims.get(kid)
        if (not row or row.get("revision")!=rev or row.get("entity_id")!=entity_id
                or row.get("topic_id")!=topic_id or not has_public_evidence(row)):
            return False
        event_id=KnowledgeEventBus.identity("KNOWLEDGE_VERIFIED",row)
        dispatch=dispatches.get("knowledge-dispatch:"+event_id)
        if clean is not None and not dispatch:
            return False
        if dispatch:
            payload=dispatch["payload"]
            if (dispatch["revision"]!=1 or payload.get("event_id")!=event_id
                    or payload.get("knowledge_id")!=kid or payload.get("revision")!=rev
                    or payload.get("entity_id")!=entity_id or payload.get("topic_id")!=topic_id
                    or payload.get("status")!="READY_FOR_DOWNSTREAM_CONSUMPTION"
                    or "CONVERSATION" not in (payload.get("targets") or [])):
                return False
    return bool(revisions)


def clean_review_enabled():
    """Separate exact-1.0 offline test scope; never authorize a live worker."""
    state=_clean_scope.get()
    if state is None:
        return False
    from qa.clean_foundation_research import require_scope
    from knowledge_layer import _request_ledger
    require_scope(os.environ)
    sha,_,_,raw=state
    return (sha==os.environ.get("GITHUB_SHA")
            and _request_ledger.get()==[(None,raw)]
            and os.environ.get("HDVIA_PUBLISHED_COGNITION","1")=="1"
            and all(os.environ.get(k,"0")=="0" for k in
                    ("HDVIA_BETA3_COGNITION_PREVIEW","HDVIA_PREVIEW_TYPED_SEED",
                     "HDVIA_PRODUCTION_LEDGER_READ","HDVIA_AI_AUTO_ENRICH",
                     "HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH",
                     "HDVIA_AUTOMATION_STOP")))


def clean_snapshot_retest(row,engine,*,ledger,store,expected_epoch,retest):
    """Freeze actual disposable ledger/dispatches, exercise real answer, recheck.

    Allows evolved synthetic claims only in this isolated CI test, not in the
    candidate-only executor. No write, permission change or historical scope.
    """
    import json
    from uuid import UUID
    from psycopg.conninfo import conninfo_to_dict
    from qa.clean_foundation_research import require_scope
    from task_checkpoint_store import PostgresTaskCheckpoints
    from knowledge_ledger import PostgresKnowledgeLedger
    from knowledge_layer import _request_ledger
    from selfqa_feedback_loop import offline
    from provider_budget import provider_budget
    from knowledge_claims import validate_ledger_record

    cfg=require_scope(os.environ)
    sha=os.environ["GITHUB_SHA"]
    epoch=UUID(str(expected_epoch))
    if (not isinstance(ledger,PostgresKnowledgeLedger)
            or not isinstance(store,PostgresTaskCheckpoints)
            or any(conninfo_to_dict(obj._dsn)!=cfg for obj in (ledger,store._ledger))):
        raise RuntimeError("Exact clean answer stores required")
    if _scope.get() is not None or _clean_scope.get() is not None:
        raise RuntimeError("Nested answer review scope")
    def snapshot():
        with ledger._connect() as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            ledger._timeouts(conn)
            version=conn.execute(
                "SELECT epoch,generation,ready FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()
        if (version is None or version[0]!=epoch or version[2] is not True
                or type(version[1]) is not int or version[1]<1):
            raise RuntimeError("Clean answer epoch mismatch")
        raw=ledger.snapshot()
        if not isinstance(raw,tuple) or len(raw)>10000 or sum(map(len,raw))>32000000:
            raise RuntimeError("Invalid clean answer snapshot")
        claims={}
        for value in raw:
            record=json.loads(value)
            kid=validate_ledger_record(record)
            if kid in claims:
                raise RuntimeError("Duplicate clean answer claim")
            claims[kid]=record
        return version,raw,claims,dispatch_snapshot(store,claims)
    before=snapshot()
    _,raw,claims,dispatches=before
    token=_request_ledger.set([(None,raw)])
    clean_token=_clean_scope.set((sha,claims,dispatches,raw))
    try:
        if not clean_review_enabled():
            raise RuntimeError("Clean answer scope unavailable")
        with offline(),provider_budget(15):
            result=retest(row,engine,lookup=lambda kid: claims.get(kid))
    finally:
        _clean_scope.reset(clean_token)
        _request_ledger.reset(token)
    if not isinstance(result,dict):
        raise RuntimeError("Invalid clean answer review")
    if before!=snapshot():
        return {**result,"state":"HOLD_LEDGER_CHANGED_DURING_RETEST",
                "revision_unchanged":False,"exact_revision_delivered":False,
                "contract_pass":False,"scope_review":"STALE_SNAPSHOT"}
    return result
