"""Exact-revision, read-only QA transport for the real answer synthesizer.

No authorization change or durable selection write. The caller must confirm
the frozen ledger and every dispatch after the offline answer completes.
"""
from contextvars import ContextVar
from contextlib import contextmanager
import os

_scope = ContextVar("hdvia_manual_frozen_answer_scope", default=None)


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
    if _scope.get() is None:
        return None
    if not manual_review_enabled():
        return False
    from knowledge_claims import has_public_evidence
    from knowledge_event_bus import KnowledgeEventBus
    _,claims,dispatches = _scope.get()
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
        if dispatch:
            payload=dispatch["payload"]
            if (dispatch["revision"]!=1 or payload.get("event_id")!=event_id
                    or payload.get("knowledge_id")!=kid or payload.get("revision")!=rev
                    or payload.get("entity_id")!=entity_id or payload.get("topic_id")!=topic_id
                    or payload.get("status")!="READY_FOR_DOWNSTREAM_CONSUMPTION"
                    or "CONVERSATION" not in (payload.get("targets") or [])):
                return False
    return bool(revisions)
