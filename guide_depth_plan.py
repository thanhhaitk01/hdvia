"""Bounded, review-only recovery of long-form narration depth.

This consumes an already checked renderer trace. Units are planning estimates,
not new facts or actual speaking time. It cannot authorize research or publish.
"""
from collections import defaultdict

POLICY = "GUIDE_DEPTH_REVIEW_WORKLIST_V1"
MAX_SCOPES = 100


def depth_worklist(report, subjects, *, target, trace_valid, requested_topics=None, coverage=None):
    if (not trace_valid or not isinstance(target,dict)
            or target.get("state") != "BELOW_TARGET"
            or type(target.get("target_seconds")) is not int
            or not 1800 <= target["target_seconds"] <= 3600
            or type(target.get("missing_units")) is not int
            or target["missing_units"] <= 0):
        return None
    from knowledge_claims import explicit_topic_id
    if not isinstance(subjects,list) or not subjects:
        return None
    subject_ids={s.get("entity_id") for s in subjects if isinstance(s,dict)
                 and isinstance(s.get("entity_id"),str) and s["entity_id"]}
    if not subject_ids:
        return None
    if requested_topics is not None and (not isinstance(requested_topics,list)
            or not requested_topics or any(not explicit_topic_id(facet) for facet in requested_topics)):
        return None
    allowed = set(requested_topics) if requested_topics is not None else None
    traces, missing = report.get("rendered_claims"), report.get("facet_gaps")
    if not isinstance(traces,list) or not isinstance(missing,list):
        return None
    shown=defaultdict(set)
    details={}
    def scope(row):
        if not isinstance(row,dict):
            return None
        eid,facet=row.get("entity_id"),row.get("facet")
        return (eid,facet) if (isinstance(eid,str) and eid in subject_ids and explicit_topic_id(facet)
                               and (allowed is None or facet in allowed)) else None
    for row in traces:
        key=scope(row)
        ids=row.get("claim_ids") if isinstance(row,dict) else None
        if key is None or not isinstance(ids,list) or not ids or any(not isinstance(v,str) or not v for v in ids):
            return None
        shown[key].update(ids)
    for row in missing:
        key=scope(row)
        reason=row.get("reason") if isinstance(row,dict) else None
        if key is None or key in shown or key in details or reason not in {"MISSING_VERIFIED_FACT","SUPPORTED_NOT_RENDERED"}:
            return None
        details[key] = ("SOURCE_DISCOVERY_REVIEW" if reason=="MISSING_VERIFIED_FACT" else "EDITORIAL_RECOVERY_REVIEW",0)
    for key,ids in shown.items():
        details[key]=("DEPTH_RESEARCH_REVIEW",len(ids))
    if (not 1<=len(details)<=MAX_SCOPES or len(details)!=report.get("requested_facets")
            or len(shown)!=report.get("spoken_facets")):
        return None
    # Bind trace scope to the original cognition coverage when supplied by the
    # answer pipeline; a swapped subject/facet must not become a research task.
    if coverage is not None:
        if not isinstance(coverage,list) or len(coverage)!=len(details):
            return None
        scoped={}
        for row in coverage:
            if not isinstance(row,dict):
                return None
            key=(row.get("entity_id"),row.get("topic_id"))
            if not all(isinstance(v,str) for v in key) or key not in details or key in scoped:
                return None
            count=row.get("fact_count")
            if type(count) is not int or count<0:
                return None
            # Rendered or editorial-recovery scopes need premise records;
            # missing scopes must not claim evidence that was not selected.
            if (details[key][0]=="SOURCE_DISCOVERY_REVIEW") != (count==0):
                return None
            scoped[key]=count
        if set(scoped)!=set(details):
            return None
    # Give missing facets priority, but still request depth for represented
    # facets when the duration target is unmet. A sparse topic gets more
    # attention than an already dense topic. Never fabricate claim quotas.
    lanes={"SOURCE_DISCOVERY_REVIEW":0,"EDITORIAL_RECOVERY_REVIEW":1,"DEPTH_RESEARCH_REVIEW":2}
    ranked=sorted(details,key=lambda key:(lanes[details[key][0]],details[key][1],key))
    weights=[3 if details[key][0]=="SOURCE_DISCOVERY_REVIEW" else
             2 if details[key][0]=="EDITORIAL_RECOVERY_REVIEW" else 1 for key in ranked]
    total=sum(weights)
    deficit=target["missing_units"]
    shares=[deficit*w//total for w in weights]
    residual=deficit-sum(shares)
    for i in range(residual):
        shares[i]+=1
    rows=[{"entity_id":key[0],"topic_id":key[1],"lane":details[key][0],
           "rendered_claim_count":details[key][1],
           "estimated_depth_units":share,"priority":i+1,
           "review_only":True,"source_read_authorized":False,
           "execution_authorized":False,"publication_authorized":False}
          for i,(key,share) in enumerate(zip(ranked,shares))]
    return {"policy":POLICY,"target_seconds":target["target_seconds"],
            "missing_units":deficit,"scopes":rows,"actual_speaking_time_verified":False,
            "review_only":True,"execution_authorized":False,"publication_authorized":False}


def reconcile_worklists(worklists, inventory, *, now):
    """Offline QA handoff: separate missing delivery from missing inventory.

    Only the frozen, supplied inventory is consulted. It cannot prove absence
    from all sources; it can identify exact reviewed pairs already present.
    Repeated duration requests remain one task, with the largest estimate.
    """
    from knowledge_claims import explicit_topic_id, has_public_evidence, latest_claims
    if now is None or not isinstance(worklists,(tuple,list)) or len(worklists)>10000:
        raise ValueError("Invalid frozen worklists")
    indexed=latest_claims(inventory)
    present={(r["entity_id"],r["topic_id"]) for r in indexed.values()
             if has_public_evidence(r,now=now)}
    groups={}
    for plan in worklists:
        if not isinstance(plan,dict) or plan.get("policy")!=POLICY or plan.get("review_only") is not True:
            raise ValueError("Invalid depth plan")
        rows=plan.get("scopes")
        seconds=plan.get("target_seconds")
        if not isinstance(rows,list) or not 1<=len(rows)<=MAX_SCOPES or type(seconds) is not int or not 1800<=seconds<=3600:
            raise ValueError("Invalid depth scope")
        seen=set()
        for r in rows:
            if (not isinstance(r,dict) or not isinstance(r.get("entity_id"),str) or not r["entity_id"]
                    or not explicit_topic_id(r.get("topic_id"))
                    or r.get("lane") not in {"SOURCE_DISCOVERY_REVIEW","EDITORIAL_RECOVERY_REVIEW","DEPTH_RESEARCH_REVIEW"}
                    or type(r.get("estimated_depth_units")) is not int or r["estimated_depth_units"]<0
                    or any(r.get(k) is not False for k in ("source_read_authorized","execution_authorized","publication_authorized"))):
                raise ValueError("Invalid review scope")
            key=(r["entity_id"],r["topic_id"])
            if key in seen:
                raise ValueError("Repeated scope within a plan")
            seen.add(key)
            group=groups.setdefault(key,{"lanes":set(),"targets":set(),"estimate":0,"observations":0})
            group["lanes"].add(r["lane"])
            group["targets"].add(seconds)
            group["estimate"]=max(group["estimate"],r["estimated_depth_units"])
            group["observations"]+=1
    result=[]
    for key,g in groups.items():
        lanes=g["lanes"]
        lane=("MIXED_DELIVERY_REVIEW" if len(lanes)>1 else next(iter(lanes)))
        if lane=="SOURCE_DISCOVERY_REVIEW" and key in present:
            lane="EXISTING_SOURCE_SCOPE_REVIEW"
        result.append({"entity_id":key[0],"topic_id":key[1],"lane":lane,
                       "reviewed_pair_in_snapshot":key in present,
                       "requested_seconds":sorted(g["targets"]),
                       "estimated_depth_units_max":g["estimate"],"observations":g["observations"],
                       "review_only":True,"source_read_authorized":False,
                       "execution_authorized":False,"publication_authorized":False})
    order={"SOURCE_DISCOVERY_REVIEW":0,"EXISTING_SOURCE_SCOPE_REVIEW":1,
           "EDITORIAL_RECOVERY_REVIEW":2,"MIXED_DELIVERY_REVIEW":3,"DEPTH_RESEARCH_REVIEW":4}
    return sorted(result,key=lambda r:(order[r["lane"]],-r["estimated_depth_units_max"],r["entity_id"],r["topic_id"]))


def coverage_review_batches(scopes, *, batch_size=50):
    """Wide-first, bounded offline review schedule over reconciled scopes.

    Each round gives every subject with outstanding work one selection before
    another round starts. Within a subject, missing evidence precedes depth;
    within the highest-priority lane, prefer less represented topics and
    then the larger estimated deficit.
    No task is dropped, executed, or granted any permission.
    """
    from collections import Counter
    from knowledge_claims import explicit_topic_id
    if type(batch_size) is not int or not 1 <= batch_size <= 100:
        raise ValueError("Invalid review batch size")
    if not isinstance(scopes, (list, tuple)) or len(scopes) > 10000:
        raise ValueError("Invalid review scopes")
    lane_order = {"SOURCE_DISCOVERY_REVIEW": 0, "EXISTING_SOURCE_SCOPE_REVIEW": 1,
                  "EDITORIAL_RECOVERY_REVIEW": 2, "MIXED_DELIVERY_REVIEW": 3,
                  "DEPTH_RESEARCH_REVIEW": 4}
    grouped = defaultdict(list)
    seen = set()
    for row in scopes:
        if not isinstance(row, dict):
            raise ValueError("Invalid review scope")
        eid, topic = row.get("entity_id"), row.get("topic_id")
        lane, estimate = row.get("lane"), row.get("estimated_depth_units_max")
        if (not isinstance(eid,str) or not 1 <= len(eid) <= 256
                or not explicit_topic_id(topic) or not isinstance(lane,str) or lane not in lane_order
                or type(estimate) is not int or estimate < 0
                or row.get("review_only") is not True
                or any(row.get(k) is not False for k in
                       ("source_read_authorized", "execution_authorized", "publication_authorized"))
                or (eid,topic) in seen):
            raise ValueError("Invalid or duplicate review scope")
        seen.add((eid,topic))
        grouped[eid].append({"entity_id":eid,"topic_id":topic,"lane":lane,
                             "estimated_depth_units_max":estimate,
                             "review_only":True,"source_read_authorized":False,
                             "execution_authorized":False,"publication_authorized":False})
    queues = {eid:sorted(rows,key=lambda r:(lane_order[r["lane"]],
                        -r["estimated_depth_units_max"],r["topic_id"]))
              for eid,rows in grouped.items()}
    ordered = []
    while queues:
        used_topics = Counter()
        # Entity order prioritizes missing scopes and larger deficits;
        # topic novelty is evaluated only within that entity's best lane.
        entities = sorted(queues,key=lambda eid:(lane_order[queues[eid][0]["lane"]],
                          -queues[eid][0]["estimated_depth_units_max"],eid))
        for eid in entities:
            queue=queues[eid]
            best_lane=queue[0]["lane"]
            index=min((i for i,r in enumerate(queue) if r["lane"]==best_lane),
                      key=lambda i:(used_topics[queue[i]["topic_id"]],
                                    -queue[i]["estimated_depth_units_max"],queue[i]["topic_id"]))
            chosen=queue.pop(index)
            ordered.append(chosen)
            used_topics[chosen["topic_id"]]+=1
            if not queue:
                del queues[eid]
    batches=[]
    for start in range(0,len(ordered),batch_size):
        rows=ordered[start:start+batch_size]
        batches.append({"batch":len(batches)+1,"scopes":rows,
                        "entity_count":len({r["entity_id"] for r in rows}),
                        "topic_count":len({r["topic_id"] for r in rows})})
    return {"policy":"HDVIA_WIDE_FIRST_REVIEW_V1","scope_count":len(ordered),
            "entity_count":len(grouped),"batch_size":batch_size,"batches":batches,
            "review_only":True,"source_read_authorized":False,
            "execution_authorized":False,"publication_authorized":False}
