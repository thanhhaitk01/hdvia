"""Read-only actual-answer retest for exact, current published revisions.

Collection completion does not certify answer quality. Use the retained
consumer receipt to bind an actual answer to the same subject, facet and
revision. Run only under the caller's isolated, local-only QA transport.
Never close a gap, grant source access or change the completion ledger.
"""
from collections import Counter
from knowledge_integrity import record_bytes,content_digest

MAX_RETESTS=6

def retest(pending,engine,*,lookup):
    from knowledge_claims import has_public_evidence,explicit_topic_id
    from knowledge_lifecycle_policy import classify
    from cognitive_evidence_bridge import typed_review
    from self_qa_loop import evaluate_case
    result={"completion_id":pending.get("completion_id"),"record_id":pending.get("record_id"),
            "task_id":pending.get("task_id"),"state":"HOLD_COLLECTION_NOT_READY_FOR_ANSWER_RETEST",
            "actual_answer_retested":False,"quality_gap_closed":False,
            "publication_authorized":False}
    if pending.get("next_action")!="RETEST_EXACT_PUBLISHED_ANSWER":
        return result
    receipt=pending.get("consumer_check") or {}
    if not isinstance(receipt,dict):
        return {**result,"state":"HOLD_MISSING_EXACT_CONSUMER_RECEIPT"}
    eid,topic,domain,q=(pending.get(k) for k in ("entity_id","topic_id","domain","question"))
    kid,revision=receipt.get("knowledge_id"),receipt.get("revision")
    if (pending.get("review_only") is not True or pending.get("source_read_authorized") is not False
            or pending.get("publication_authorized") is not False
            or receipt.get("status")!="SELECTED_FOR_SYNTHESIS" or receipt.get("consumer_confirmed") is not True
            or receipt.get("entity_id")!=eid or receipt.get("topic_id")!=topic
            or not isinstance(eid,str) or not explicit_topic_id(topic)
            or not isinstance(kid,str) or type(revision) is not int or revision<1
            or not isinstance(q,str) or not 0<len(q)<=2500 or not isinstance(domain,str)):
        return {**result,"state":"HOLD_MISSING_EXACT_CONSUMER_RECEIPT"}
    if classify(domain,q)["kind"]!="DURABLE_KNOWLEDGE":
        return {**result,"state":"HOLD_NON_DURABLE_RETEST"}
    requested=pending.get("required_claim_scopes") or [{"entity_id":eid,"topic_id":topic}]
    if (not isinstance(requested,list) or len(requested)!=1
            or requested[0]!={"entity_id":eid,"topic_id":topic}):
        return {**result,"state":"HOLD_REMAINING_OR_MIXED_SCOPE"}
    current=lookup(kid)
    if (not isinstance(current,dict) or not has_public_evidence(current)
            or current.get("knowledge_id")!=kid or current.get("revision")!=revision
            or current.get("entity_id")!=eid or current.get("topic_id")!=topic
            or current.get("related_entity_id")):
        return {**result,"state":"HOLD_CURRENT_REVISION_MISMATCH"}
    before=content_digest(record_bytes(current))
    answer=engine.answer(q,allow_inline_research=False)
    review=typed_review(answer)
    grade=evaluate_case(q,domain,answer)
    exact=any(isinstance(e,dict) and e.get("entity_id")==eid
              and e.get("claim_key")==topic and e.get("status")=="VERIFIED"
              and {"knowledge_id":kid,"revision":revision} in (e.get("claim_revisions") or [])
              and bool(set(current.get("sources") or []) & set(e.get("source_urls") or []))
              for e in answer.get("knowledge_evidence",[]))
    scope=any(r.get("entity_id")==eid and r.get("topic_id")==topic and r.get("state")=="TRACEABLE"
              for r in review.get("matrix",[]))
    latest=lookup(kid)
    unchanged=(isinstance(latest,dict) and content_digest(record_bytes(latest))==before)
    passed=(unchanged and exact and scope and review.get("status")=="TRACEABLE_SCOPE"
            and grade["ok"] and answer.get("data_status")=="VERIFIED")
    return {**result,"state":("TRACEABLE_ACTUAL_ANSWER_EDITORIAL_REVIEW_REQUIRED" if passed
                              else "HOLD_ACTUAL_ANSWER_OR_REVISION_GAP"),
            "actual_answer_retested":True,"exact_revision_delivered":exact,"revision_unchanged":unchanged,
            "contract_pass":bool(grade["ok"]),"scope_review":review.get("status"),
            "answer_sha256":content_digest(record_bytes({"answer":answer.get("answer")})),
            "knowledge_id":kid,"revision":revision,"failures":grade["failures"]}

def retained_pending(root,ledger,*,run_number=1):
    """Reconcile retained scheduler identities against the current ledger.

    A saved review is a hint only. Never use its cached consumer receipt as
    evidence, and never enumerate beyond the existing bounded queue.
    """
    from pathlib import Path
    from continuous_learning_worker import load_candidate_queue
    doc=load_candidate_queue(Path(root)/"data/acquisition/continuous_learning_candidates.json")
    saved=doc.get("quality_review",[])
    if not isinstance(saved,list) or len(saved)>5000:
        raise ValueError("Invalid retained quality review inventory")
    if type(run_number) is not int or run_number<1:
        raise ValueError("Invalid review rotation")
    # Validate every envelope locally, but avoid thousands of shared-ledger
    # reads just to perform at most six answer retests in this cycle.
    pending={}
    for item in saved:
        if (not isinstance(item,dict) or set(item)!={"identity","review"}
                or not isinstance(item["identity"],dict) or not isinstance(item["review"],dict)):
            raise ValueError("Invalid retained quality review entry")
    # Saved metadata is used only for ordering. Each selected receipt is
    # re-read from the ledger; reserve separate rotating capacity for holds.
    ready=[item for item in saved if item["review"].get("next_action")=="RETEST_EXACT_PUBLISHED_ANSWER"]
    held=[item for item in saved if item["review"].get("next_action")!="RETEST_EXACT_PUBLISHED_ANSWER"]
    def window(items,cap):
        if not items: return []
        start=(run_number-1)*cap%len(items)
        return (items[start:]+items[:start])[:cap]
    for item in window(ready,24)+window(held,24):
        current=ledger.pending_quality_review(item["identity"])
        if current and current["completion_id"]==item["review"].get("completion_id"):
            pending[current["completion_id"]]=current
    return pending


def batch(pending,engine,*,lookup,run_number=1):
    if not isinstance(pending,list) or len(pending)>5100 or type(run_number) is not int or run_number<1:
        raise ValueError("Invalid bounded quality review inventory")
    ids=set()
    rows=[]
    for row in pending:
        cid=row.get("completion_id") if isinstance(row,dict) else None
        if not isinstance(cid,str) or not cid or cid in ids:
            raise ValueError("Invalid or duplicate completion identity")
        ids.add(cid)
    # Keep actual-answer candidates first, but rotate within each priority
    # lane so repeatedly held low IDs cannot starve later candidates.
    ready=sorted((r for r in pending if r.get("next_action")=="RETEST_EXACT_PUBLISHED_ANSWER"),
                 key=lambda r:r["completion_id"])
    held=sorted((r for r in pending if r.get("next_action")!="RETEST_EXACT_PUBLISHED_ANSWER"),
                key=lambda r:r["completion_id"])
    def rotated(items):
        if not items:
            return []
        start=(run_number-1)%len(items)
        return items[start:]+items[:start]
    for row in (rotated(ready)+rotated(held))[:MAX_RETESTS]:
        rows.append(retest(row,engine,lookup=lookup))
    return {"pending":len(pending),"inspected":len(rows),
            "actual_answer_retests":sum(r["actual_answer_retested"] for r in rows),
            "states":dict(Counter(r["state"] for r in rows)),"rows":rows,
            "quality_gaps_closed":0,"score_delta":0,"publication_authorized":False}


def retained_controls(claims,engine,*,lookup,run_number):
    """Actual answer path positive/negative controls; no completion writes.
    The synthetic receipt is labelled as a control and excluded from live
    completion metrics. Only retained durable cultural/religious claims.
    """
    from knowledge_cognition import BY_ID
    from qa.heritage_answer_regression import depth_expected_domain
    rows=sorted((r for r in claims if r.get("topic_id") in {"topic:18/customs","topic:20"}),
                key=lambda r:r["knowledge_id"])
    if type(run_number) is not int or run_number<1 or not rows:
        raise ValueError("Missing retained control inventory")
    start=(run_number-1)*2%len(rows)
    picked=(rows[start:]+rows[:start])[:2]
    out=[]
    for claim in picked:
        eid,topic,kid,rev=(claim[k] for k in ("entity_id","topic_id","knowledge_id","revision"))
        pending={"completion_id":"control:"+kid,"record_id":"control:"+str(rev),
                 "entity_id":eid,"topic_id":topic,"domain":depth_expected_domain(topic),
                 "question":BY_ID[topic][2][0]+" "+claim["entity"],
                 "next_action":"RETEST_EXACT_PUBLISHED_ANSWER","review_only":True,
                 "source_read_authorized":False,"publication_authorized":False,
                 "consumer_check":{"status":"SELECTED_FOR_SYNTHESIS","consumer_confirmed":True,
                   "entity_id":eid,"topic_id":topic,"knowledge_id":kid,"revision":rev}}
        actual=retest(pending,engine,lookup=lookup)
        stale={**pending,"consumer_check":{**pending["consumer_check"],"revision":rev+1}}
        negative=retest(stale,engine,lookup=lookup)
        if negative["actual_answer_retested"] or negative["state"]!="HOLD_CURRENT_REVISION_MISMATCH":
            raise ValueError("Stale retained revision was not held")
        out.append({"positive":actual,"stale_revision_control":negative,
                    "origin":"EXPLICIT_RETAINED_CLAIM_CONTROL_NOT_RESEARCH_COMPLETION"})
    return {"controls":len(out),"actual_answer_retests":sum(r["positive"]["actual_answer_retested"] for r in out),
            "traceable_contract_passes":sum(r["positive"]["state"]=="TRACEABLE_ACTUAL_ANSWER_EDITORIAL_REVIEW_REQUIRED" for r in out),
            "stale_revision_holds":len(out),"rows":out,"live_new_claims":0,
            "publication_authorized":False,"quality_gaps_closed":0}
