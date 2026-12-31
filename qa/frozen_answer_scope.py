"""Exact-revision, read-only QA transport for the real answer synthesizer.

No authorization change or durable selection write. The caller must confirm
the frozen ledger and every dispatch after the offline answer completes.
"""
from contextvars import ContextVar
from contextlib import contextmanager
import os

_scope = ContextVar("hdvia_manual_frozen_answer_scope", default=None)
_clean_scope = ContextVar("hdvia_clean_frozen_answer_scope", default=None)
_stopped_scope = ContextVar("hdvia_stopped_frozen_answer_scope", default=None)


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


@contextmanager
def stopped_review_scope(ledger, store, *, supplement=None, target_sha=None, target_tree=None, instant=None):
    """Read-only answer selection for the reviewed Self-QA score while stopped."""
    import json
    from knowledge_claims import validate_ledger_record
    from knowledge_layer import stopped_qa_snapshot

    if any(scope.get() is not None for scope in (_scope, _clean_scope, _stopped_scope)):
        raise RuntimeError("Nested answer review scope")
    with stopped_qa_snapshot(ledger, supplement=supplement, target_sha=target_sha,
                             target_tree=target_tree, instant=instant) as (raw, summary):
        if not isinstance(raw, tuple) or len(raw) > 10000 or sum(map(len, raw)) > 32_000_000:
            raise RuntimeError("Invalid stopped QA snapshot")
        claims = {}
        for value in raw:
            record = json.loads(value)
            key = validate_ledger_record(record)
            if key in claims:
                raise RuntimeError("Duplicate stopped QA claim")
            claims[key] = record
        if instant is not None and supplement is None:
            from qa.reviewed_snapshot import check_clock
            check_clock(claims.values(), instant)
        dispatches = dispatch_snapshot(store, claims)
        from qa.retrieval_diagnostics import inventory_context
        token = _stopped_scope.set((claims, dispatches))
        try:
            with inventory_context():
                yield summary
        finally:
            _stopped_scope.reset(token)
        if dispatch_snapshot(store, claims) != dispatches:
            raise RuntimeError("Stopped QA dispatch inventory changed")


def stopped_review_enabled():
    return (_stopped_scope.get() is not None and os.environ.get("VERCEL_ENV") == "qa"
            and os.environ.get("HDVIA_AUTOMATION_STOP") == "1")



def stopped_reference_answer(result):
    """Bind an exact reference selection to the frozen claim and dispatch."""
    if not result or not stopped_review_enabled():
        return None
    evidence = result["knowledge_evidence"]
    if len(evidence) != 1:
        return None
    row = evidence[0]
    if frozen_selection(row["entity_id"], row["claim_key"], row["claim_revisions"]):
        return result
    return None


def frozen_selection(entity_id, topic_id, revisions):
    clean=_clean_scope.get()
    if clean is not None:
        if not clean_review_enabled():
            return False
        _,claims,dispatches,_=clean
    elif _stopped_scope.get() is not None:
        if not stopped_review_enabled():
            return False
        claims,dispatches = _stopped_scope.get()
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
        if dispatch is not None:
            from knowledge_sync_engine import matches_ready_dispatch
            if not matches_ready_dispatch(dispatch, event_id, row):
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


def clean_snapshot_retest(row,engine,*,ledger,store,expected_epoch,retest,scoped=False):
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
    if _scope.get() is not None or _clean_scope.get() is not None or _request_ledger.get() is not None:
        raise RuntimeError("Nested answer review scope")
    if type(scoped) is not bool:
        raise ValueError("Invalid scoped review mode")
    subject_id=None
    subject_ids=[]
    if scoped:
        # Bounded explicit stable requests only. A partial ledger cannot
        # be substituted for an arbitrary request or operational specialist.
        from knowledge_recognition import recognize, normalize
        query=row.get("question")
        if not isinstance(query,str) or not 0<len(query)<=250:
            raise ValueError("Invalid scoped conversation question")
        recognition=recognize(query)
        subjects=recognition.get("entities") or []
        mapping={"HISTORY":("lịch sử","topic:09"),
                 "CULTURE":("văn hóa","topic:18"),
                 "ARCHITECTURE":("kiến trúc","topic:27"),
                 "FOOD":("ẩm thực","topic:26"),
                 "RELIGION":("tôn giáo","topic:20")}
        topic=mapping.get(row.get("domain"))
        if (not 1<=len(subjects)<=2 or recognition.get("ambiguities")
                or recognition.get("unresolved_specific")
                or any(e.get("recognition_status") not in {"CATALOG","NAME_REFERENCE","ADMIN_REFERENCE"}
                       or not e.get("is_geographic") for e in subjects)):
            raise ValueError("Unsupported scoped conversation request")
        subject_ids=[e["entity_id"] for e in subjects]
        names=[normalize(e["name"]) for e in subjects]
        normalized=normalize(query)
        purpose=recognition.get("purpose")
        # Explicit two-facet historical/cultural query or guide draft. Both
        # use the same subject view; no general script or live-route claim.
        combined=row.get("domain") in {"GENERAL_QA","GUIDE_SCRIPT"} and row.get("topic_ids")==["topic:09","topic:18"]
        guide=row.get("domain")=="GUIDE_SCRIPT" and row.get("topic_id")=="topic:09"
        if len(subjects)==1 and (combined or guide):
            name=names[0]
            if subject_ids[0]!=row.get("entity_id"):
                raise ValueError("Unsupported scoped conversation request")
            allowed=({"lịch sử và văn hóa "+name} if combined and row["domain"]=="GENERAL_QA"
                     else {"thuyết minh lịch sử và văn hóa "+name} if combined
                     else {"thuyết minh lịch sử "+name})
            expected="LOOKUP" if row["domain"]=="GENERAL_QA" else "GUIDE_SCRIPT"
            if purpose!=expected or normalized not in allowed:
                raise ValueError("Unsupported scoped conversation request")
            subject_id=subject_ids[0]
        else:
            if not topic or row.get("topic_id")!=topic[1]:
                raise ValueError("Unsupported scoped conversation request")
            label=normalize(topic[0])
            if len(subjects)==1:
                if (purpose!="LOOKUP" or subject_ids[0]!=row.get("entity_id")
                        or normalized not in {label+" "+names[0],label+" của "+names[0],names[0]+" "+label}):
                    raise ValueError("Unsupported scoped conversation request")
                subject_id=subject_ids[0]
            else:
                a,b=names
                if (purpose!="COMPARE" or len(set(subject_ids))!=2
                        or row.get("entity_ids")!=subject_ids or row.get("entity_id") is not None
                        or normalized not in {"so sánh "+label+" "+a+" và "+b,
                                              "so sánh "+a+" và "+b+" về "+label}):
                    raise ValueError("Unsupported scoped conversation request")
    def snapshot():
        with ledger._connect() as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            ledger._timeouts(conn)
            version=conn.execute(
                "SELECT epoch,generation,ready FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()
        if (version is None or version[0]!=epoch or version[2] is not True
                or type(version[1]) is not int or version[1]<1):
            raise RuntimeError("Clean answer epoch mismatch")
        if scoped:
            selected_version,selected=ledger.scoped_subject_snapshot(subject_ids,limit=2000)
            if selected_version!=version[:2]:
                raise RuntimeError("Scoped conversation generation changed before freeze")
            raw=tuple(json.dumps(r,sort_keys=True,allow_nan=False) for r in selected)
        else:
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
        if scoped:
            # Do not return the stale answer text or its old evidence.
            return {"state":"HOLD_LEDGER_CHANGED_DURING_RETEST",
                    "revision_unchanged":False,"exact_revision_delivered":False,
                    "contract_pass":False,"scope_review":"STALE_SNAPSHOT",
                    "answer":"","knowledge_evidence":[],"production_authorized":False}
        return {**result,"state":"HOLD_LEDGER_CHANGED_DURING_RETEST",
                "revision_unchanged":False,"exact_revision_delivered":False,
                "contract_pass":False,"scope_review":"STALE_SNAPSHOT"}
    if scoped:
        # Explicitly distinguish this restricted QA path from a complete
        # request-wide snapshot and from the production transport.
        return {**result,"scoped_conversation_trial":{
            "state":"ISOLATED_QA_ONLY","entity_id":subject_id,"entity_ids":subject_ids,
            "epoch":str(before[0][0]),"generation":before[0][1],
            "selected_rows":len(raw),"full_snapshot_used":False,
            "production_authorized":False,"quality_accepted":False}}
    return result


_live_probe = ContextVar("hdvia_fixed_probe_scope", default=None)


@contextmanager
def live_probe_scope():
    """Bind a single diagnostic to the *already read* Production snapshot.

    No external rows, credential lookup, dispatch, cache fallback, or DB access.
    Freshly decode immutable database values independently of the answer.
    """
    import json
    from knowledge_claims import validate_ledger_record
    from knowledge_layer import _request_ledger, request_knowledge_diagnostic
    from production_knowledge_reader import production_read_enabled

    if any(scope.get() is not None for scope in (_scope, _clean_scope, _stopped_scope, _live_probe)):
        raise RuntimeError("Nested answer review scope")
    view = _request_ledger.get()
    trace = request_knowledge_diagnostic()
    if (not production_read_enabled() or not view
            or trace.get("state") != "LEDGER_VIEW_AVAILABLE"
            or trace.get("authority") != "PRODUCTION_READER"
            or view[0][0] is not None):
        raise RuntimeError("No live probe view")
    raw = view[0][1]
    if not isinstance(raw, tuple) or not 0 < len(raw) <= 10000 or sum(map(len, raw)) > 32_000_000:
        raise RuntimeError("Invalid live probe view")
    claims = {}
    for value in raw:
        record = json.loads(value)
        key = validate_ledger_record(record)
        if key in claims or "revision" not in record:
            raise RuntimeError("Ambiguous live probe revision")
        if (record.get("publication_authorized") is True
                and record.get("publication_status") == "APPROVED_FOR_PUBLICATION"):
            claims[key] = record
        else:
            claims[key] = None
    token = _live_probe.set((view, {k:v for k,v in claims.items() if v is not None}))
    try:
        yield
    finally:
        _live_probe.reset(token)


def review_claims():
    """Select the independent active authority for content examination."""
    if _stopped_scope.get() is not None:
        return _stopped_scope.get()[0] if stopped_review_enabled() else {}
    if _clean_scope.get() is not None:
        return _clean_scope.get()[1] if clean_review_enabled() else {}
    if _scope.get() is not None:
        return _scope.get()[1] if manual_review_enabled() else {}
    probe = _live_probe.get()
    if probe is not None:
        from knowledge_layer import _request_ledger
        return probe[1] if _request_ledger.get() is probe[0] else {}
    from knowledge_layer import load_typed_claims, shared_knowledge_authority
    return {} if shared_knowledge_authority() else {r["knowledge_id"]: r for r in load_typed_claims()}


def matches_review_evidence(evidence, *, instant):
    """Require the current authoritative record, never a self-certified answer.

    Use a frozen scope when provided. File-only jobs may consult the same
    published file ledger. Never open a shared connection to grade an answer.
    """
    from knowledge_claims import claim_source_urls, has_public_evidence
    from knowledge_cognition import _typed_value

    eid, topic = evidence["entity_id"], evidence["claim_key"]
    refs = evidence["claim_revisions"]
    selected = frozen_selection(eid, topic, refs)
    if selected is False:
        return False
    claims = review_claims()
    urls = set()
    for ref in refs:
        record = claims.get(ref["knowledge_id"])
        if (not record or not has_public_evidence(record, now=instant)
                or record.get("entity_id") != eid or record.get("entity") != evidence.get("subject")
                or record.get("topic_id") != topic or record.get("revision") != ref["revision"]
                or record.get("valid_from") != evidence.get("valid_from")
                or record.get("valid_to") != evidence.get("valid_to")
                or (evidence.get("rights_verified") and record.get("rights_verified") is not True)):
            return False
        # Reproduce the qualified display from the authoritative record.
        # The answer cannot supply its own scope, date, unit or rounded figure.
        job = {"entity": {"entity_id": eid}, "facet": topic}
        if topic == "topic:27":
            # Display qualification checks the canonical location as well as
            # its ID. Two copies of the same wrong label must not validate it.
            from knowledge_recognition import recognize
            label = record.get("entity")
            if not isinstance(label, str) or not label.strip() or len(label) > 200:
                return False
            match = recognize(label)
            places = match.get("entities") or ()
            if (len(places) != 1 or match.get("ambiguities") or match.get("unresolved_specific")
                    or match.get("unresolved_geographic_mentions")
                    or not places[0].get("is_geographic") or places[0].get("entity_id") != eid
                    or places[0].get("name") != label
                    or places[0].get("recognition_status") not in ("CATALOG", "NAME_REFERENCE", "ADMIN_REFERENCE")):
                return False
            job["entity"]["name"] = places[0]["name"]
        rendered = _typed_value(record, job, None)
        if not rendered or rendered != evidence.get("fact"):
            return False
        urls.update(claim_source_urls(record))
    return bool(urls) and set(evidence["source_urls"]) == urls
