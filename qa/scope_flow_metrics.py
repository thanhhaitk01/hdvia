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
