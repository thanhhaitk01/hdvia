"""Independent scope-level retrieval diagnostics; never a factuality score."""
import re
from collections import Counter, defaultdict


def scope_flow_metrics(checks):
    from knowledge_claims import explicit_topic_id
    observed = defaultdict(set)
    invalid = 0
    for check in checks:
        if not isinstance(check,dict):
            continue
        audit=check.get("independent_audit")
        retrieval=audit.get("retrieval") if isinstance(audit,dict) else None
        if not isinstance(retrieval,dict) or retrieval.get("availability")!="OBSERVED":
            continue
        probes=retrieval.get("probes",[])
        if not isinstance(probes,list):
            invalid+=1
            continue
        for probe in probes:
            if not isinstance(probe,dict):
                invalid += 1
                continue
            key,topic,scope=probe.get("scope_key"),probe.get("topic"),probe.get("scope")
            present,delivered=probe.get("in_snapshot"),probe.get("delivered")
            if (not isinstance(key,str) or not re.fullmatch(r"[0-9a-f]{64}",key)
                    or not explicit_topic_id(topic) or scope not in (None,"NEARBY_POI_RELATION")
                    or (scope and topic!="topic:01") or type(present) is not bool
                    or type(delivered) is not bool or (delivered and not present)):
                invalid += 1
                continue
            observed[key].add((topic,scope,present,delivered))
    totals=Counter()
    topics=defaultdict(Counter)
    for rows in observed.values():
        identity={(topic,scope,present) for topic,scope,present,_ in rows}
        if len(identity)!=1:
            totals["CONFLICTING_OBSERVATIONS"]+=1
            continue
        (topic,_,present),=identity
        shown={delivered for *_,delivered in rows}
        state=("MISSING_IN_SNAPSHOT" if not present else
               "MIXED_DELIVERY" if len(shown)>1 else
               "TRACE_FOUND" if True in shown else "PRESENT_NOT_DELIVERED")
        totals[state]+=1
        topics[topic][state]+=1
    return {"policy":"EXACT_SCOPE_FLOW_DIAGNOSTICS_V1","unique_scopes":len(observed),
            "invalid_probes":invalid,"states":dict(sorted(totals.items())),
            "by_topic":{k:dict(sorted(v.items())) for k,v in sorted(topics.items())},
            "score_effect":False,"execution_authorized":False,
            "publication_authorized":False,"semantic_correctness_verified":False}


def budgeted_repair_review(worklist, *, limit=25):
    """Greedy marginal coverage over exact failed-case group pointers.

    A covered row means at least one review assignment touches that row,
    not that the answer is repaired. All unselected scopes remain deferred.
    """
    from knowledge_claims import explicit_topic_id
    if (type(limit) is not int or not 1 <= limit <= 100
            or not isinstance(worklist,dict)
            or any(worklist.get(k) is not False for k in
                   ("score_effect","publication_authorized","execution_authorized"))):
        raise ValueError("Invalid worklist review budget")
    groups=worklist.get("groups")
    if not isinstance(groups,list) or len(groups)>5000:
        raise ValueError("Invalid repair groups")
    pending={}
    all_rows=set()
    for group in groups:
        if not isinstance(group,dict):
            raise ValueError("Invalid repair group")
        key,lane,topic=group.get("scope_key"),group.get("lane"),group.get("topic")
        rows=group.get("case_rows")
        scope=group.get("scope")
        if (not isinstance(key,str) or not re.fullmatch(r"[0-9a-f]{64}",key)
                or key in pending or lane not in ("RETRIEVAL_REVIEW","RESEARCH_SCOPE")
                or not explicit_topic_id(topic) or scope not in (None,"NEARBY_POI_RELATION")
                or (scope and topic!="topic:01") or not isinstance(rows,list)
                or not 1<=len(rows)<=5000 or any(type(r) is not int or not 1<=r<=5000 for r in rows)
                or len(rows)!=len(set(rows)) or group.get("case_count")!=len(rows)):
            raise ValueError("Invalid exact repair scope")
        pending[key]=(lane,topic,set(rows),scope)
        all_rows.update(rows)
    touched=set()
    selected=[]
    while pending and len(selected)<limit:
        key=min(pending,key=lambda k:(-len(pending[k][2]-touched),
                                     pending[k][0]!="RETRIEVAL_REVIEW",
                                     -len(pending[k][2]),k))
        lane,topic,rows,scope=pending.pop(key)
        marginal=len(rows-touched)
        touched.update(rows)
        selected.append({"scope_key":key,"topic":topic,"lane":lane,
                          **({"scope":scope} if scope else {}),
                         "case_rows":sorted(rows),"newly_touched_rows":marginal})
    return {"policy":"BUDGETED_EXACT_REPAIR_REVIEW_V1","budget":limit,
            "total_groups":len(groups),"selected_group_count":len(selected),
            "deferred_group_count":len(pending),"eligible_failed_rows":len(all_rows),
            "touched_failed_rows":len(touched),"untouched_failed_rows":len(all_rows-touched),
            "selected_groups":selected,"deferred_scope_keys":sorted(pending),
            "review_only":True,"score_effect":False,"quality_gap_closed":False,
            "execution_authorized":False,"publication_authorized":False}
