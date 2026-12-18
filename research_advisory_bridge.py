"""Bridge research checkpoints to grouped, governed advisory requests.

Pure planning: no network, credentials, user prompts, knowledge writes or rollout.
A runtime worker must separately authorize and execute an advisory request.
"""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import argparse
import hashlib
import json
import re

from hdvia_advisory_learning import route
from hdvia_free_advisory_gateway import PROVIDERS, POLICY_VERSION, authorization
from hdvia_automation_control import digest, require

ACTIONS = {
    "RESOLVE_NAME_TYPE_AND_LOCALITY": "IDENTITY_RESEARCH",
    "FIND_OFFICIAL_DATED_IDENTITY_EVIDENCE": "AUTHORITATIVE_SOURCE",
    "CHECK_INDEPENDENT_SCOPED_IDENTITY": "AUTHORITATIVE_SOURCE",
    "ASSESS_DOCUMENT_ACCESS_AND_CLAIM_RELEVANCE": "DOCUMENT_REVIEW",
    "CHECK_ACCESS_TERMS_AND_CLAIM_SCOPE": "DOCUMENT_REVIEW",
    "FIND_DIFFERENT_APPROVED_PROVIDER": "GEMINI_METHOD",
    "REPLAN_SEARCH_QUERY_OR_PROVIDER": "GEMINI_METHOD",
    "RESUME_SCHOLARLY_METADATA_DISCOVERY": "BOUNDED_SOURCE_RESEARCH",
}

def plan(checkpoint, *, now=None):
    require(isinstance(checkpoint, dict) and checkpoint.get("schema_version") == 1
            and checkpoint.get("policy") == "QA_CONTINUATION_HISTORY_ONLY"
            and type(checkpoint.get("verified_claims")) is int
            and checkpoint["verified_claims"] == 0
            and type(checkpoint.get("published")) is int
            and checkpoint["published"] == 0, "unsafe checkpoint")
    rows = checkpoint.get("rows")
    require(isinstance(rows, list) and len(rows) <= 12, "invalid research batch")
    routed, blocked, ids = [], [], set()
    for row in rows:
        require(isinstance(row, dict), "invalid task")
        wid = row.get("work_id")
        require(isinstance(wid, str) and re.fullmatch(r"handoff:[0-9a-f]{24}", wid)
                and wid not in ids, "duplicate or invalid work identity")
        ids.add(wid)
        require(all(row.get(k) is False for k in
                    ("identity_verified", "claim_verified", "publication_authorized")),
                "unexpected verification or publication state")
        action = row.get("next_action")
        require(isinstance(action, str) and action in ACTIONS, "unsupported action")
        history = row.get("history")
        require(isinstance(history, list) and len(history) <= 2
                and all(isinstance(h,dict) and isinstance(h.get("strategy"),str)
                        and isinstance(h.get("metadata_leads"),list)
                        and len(h["metadata_leads"])<=3
                        and all(isinstance(m,dict) and m.get("claim_verified") is False
                                for m in h["metadata_leads"]) for h in history),
                "invalid history")
        strategies = {h["strategy"] for h in history}
        require(len(strategies)==len(history) and strategies <=
                {"CROSSREF_BIBLIOGRAPHIC","CROSSREF_TITLE_ONLY"}, "invalid strategies")
        lane=ACTIONS[action]
        # The generic Gemini prompt is appropriate only when both bounded
        # search methods were attempted and no name-matched metadata exists.
        if lane == "GEMINI_METHOD":
            if strategies != {"CROSSREF_BIBLIOGRAPHIC","CROSSREF_TITLE_ONLY"} or any(
                    m.get("entity_title_mention") is True for h in history for m in h["metadata_leads"]):
                lane="REVIEW_BEFORE_ADVISORY"
            else:
                blocked.append(wid)
        routed.append({"work_id":wid,"action":action,"lane":lane,
                       "publication_authorized":False,"claim_verified":False})
    requests=[]
    if blocked:
        method="PUBLIC_SOURCE_METHOD"
        decision=route("NO_PUBLIC_LEAD")
        require(decision["channel"]=="GEMINI" and decision["advice_is_evidence"] is False,
                "advisory policy mismatch")
        # Same ID as consult(), so repeated batches cannot spend a new
        # provider call on the identical fixed method.
        requests.append({"request_id":digest([POLICY_VERSION,"gemini",method]),
                         "provider":"gemini","model":PROVIDERS["gemini"]["model"],
                         "method":method,"work_ids":sorted(blocked),
                         "authorization_status":authorization("gemini", now or datetime.now(timezone.utc)),
                         "state":"WAITING_AUTHORIZED_DURABLE_EXECUTOR",
                         "advice_is_evidence":False,"publication_authorized":False})
    return {"policy":"RESEARCH_ADVISORY_PLAN_ONLY","tasks":len(rows),
            "lanes":dict(Counter(r["lane"] for r in routed)),
            "routes":sorted(routed,key=lambda r:r["work_id"]),
            "requests":requests,"external_ai_calls":0,
            "verified_claims":0,"published":0,"automatic_rollout":False}

def plan_runtime_gaps(tasks, execution, *, limit=24):
    """Plan next steps from the existing loop's public catalog gap results.

    No provider requests, changes to tasks, claims, or completion decisions.
    Actual strategy history is not inferred from repeated attempts or missing
    observations. Gemini remains blocked until a distinct-method history exists.
    """
    require(type(limit) is int and 1<=limit<=100,"invalid plan limit")
    require(isinstance(tasks,list) and isinstance(execution,dict),"invalid runtime input")
    targets={}
    for task in tasks[:limit]:
        if (isinstance(task,dict) and isinstance(task.get("task_id"),str)
                and isinstance(task.get("recognition_gap_key"),str)
                and isinstance(task.get("candidate_id"),str)
                and task["candidate_id"].startswith("gap:")
                and task.get("curator_approved_for_publication") is False):
            targets[task["task_id"]]=task
    seen=set()
    rows=[]
    for item in execution.get("collected",[]):
        if not isinstance(item,dict) or item.get("task_id") not in targets: continue
        tid=item["task_id"]
        require(tid not in seen,"duplicate runtime result")
        seen.add(tid)
        pipe=item.get("internet_pipeline") or {}
        evidence=pipe.get("evidence") or {}
        fetch=pipe.get("fetch") or {}
        promotion=pipe.get("promotion") or {}
        require(promotion.get("promoted") is not True,"unexpected candidate publication")
        status=str(evidence.get("status") or "UNVERIFIED").upper()
        sources=fetch.get("sources") or []
        reachable=sum(isinstance(s,dict) and s.get("ok") is True for s in sources)
        review=targets[tid].get("research_reference_review")
        alternate=targets[tid].get("research_alternate_source")
        method="EXISTING_DOMAIN_COLLECTOR"
        references=[]
        assessment=None
        if review is not None:
            require(len(sources)==1 and sources[0].get("source")==review["source_id"] and not evidence.get("selected"),"reference review contract mismatch")
            method="SCOPED_REFERENCE_READ"
            references=[review["reference_id"]]
            data=sources[0].get("data")
            if isinstance(data,dict) and data.get("reference_only") is True:
                require(data.get("reference_id")==review["reference_id"] and data.get("claim_verified") is False and data.get("identity_verified") is False,"invalid reference assessment")
                assessment={k:data.get(k) for k in ("reference_id","review_status","name_match","locality_mention","revision","record_sha256")}
        elif alternate is not None:
            require(len(sources)==1 and sources[0].get("source")==alternate and not evidence.get("selected"),"alternate collector contract mismatch")
            method="SCOPED_ALTERNATE_TEXT_SEARCH"
            data=sources[0].get("data")
            if isinstance(data,dict) and data.get("reference_only") is True:
                for ref in data.get("reference_ids",[])[:3]:
                    if alternate=="wikidata" and isinstance(ref,str) and re.fullmatch(r"Q[1-9][0-9]{0,15}",ref): references.append(ref)
                    elif alternate in {"wikipedia","wikivoyage"} and type(ref) is int and 0<ref<10**16: references.append("page:"+str(ref))
        if evidence.get("conflicts") or status=="CONFLICT":
            action="CHECK_INDEPENDENT_SCOPED_IDENTITY"
        elif promotion.get("reason")=="HELD_FOR_IDENTITY_AND_CURATOR_REVIEW" or evidence.get("selected"):
            action="REVIEW_CANDIDATE_EVIDENCE"
        elif status=="LIVE_UNAVAILABLE" or (sources and not reachable):
            action="WAIT_PROVIDER_RECOVERY"
        elif review is not None:
            action="REVIEW_IDENTITY_CANDIDATE" if assessment and assessment["review_status"]=="IDENTITY_CANDIDATE" else "REFERENCE_SCOPE_UNRESOLVED"
        elif references:
            action="REVIEW_REFERENCE_CANDIDATES"
        else:
            action="DISCOVER_APPROVED_SOURCE"
        from source_registry import SOURCES
        # Record only observed, registered source IDs and coarse outcomes.
        # A different response or timestamp is not a different strategy.
        observed_sources=sorted({s["source"] for s in sources if isinstance(s,dict)
                                 and s.get("source") in SOURCES})
        rows.append({"observed_source_ids":observed_sources,
                     "method_id":method,"reference_ids":list(dict.fromkeys(references)),
                     "reference_assessment":assessment,
                     "task_id":tid,"candidate_id":targets[tid]["candidate_id"],
                     "action":action,"reachable_sources":reachable,
                     "strategy_history_available":False,"advisory_authorized":False,
                     "claim_verified":False,"publication_authorized":False})
    return {"policy":"RUNTIME_GAP_ADVISORY_SHADOW_ONLY","scoped_tasks":len(targets),
            "observed_results":len(rows),"lanes":dict(Counter(r["action"] for r in rows)),
            "rows":sorted(rows,key=lambda r:r["task_id"]),"external_ai_calls":0,
            "additional_source_requests":0,"verified_claims":0,"published":0,
            "gemini_ready":False,"execution_authorized":False}


def validate_reference_assessment(assessment, method, refs):
    if assessment is None:
        return None
    require(method=="SCOPED_REFERENCE_READ" and isinstance(assessment,dict)
            and set(assessment)=={"reference_id","review_status","name_match","locality_mention","revision","record_sha256"}
            and refs==[assessment["reference_id"]]
            and assessment["review_status"] in {"IDENTITY_CANDIDATE","SCOPE_UNRESOLVED"}
            and type(assessment["name_match"]) is bool
            and type(assessment["locality_mention"]) is bool
            and type(assessment["revision"]) is int and assessment["revision"]>0
            and isinstance(assessment["record_sha256"],str)
            and re.fullmatch(r"[0-9a-f]{64}",assessment["record_sha256"])
            and (assessment["review_status"]=="IDENTITY_CANDIDATE")==
                (assessment["name_match"] and assessment["locality_mention"]),
            "invalid retained reference assessment")
    return dict(assessment)


def update_runtime_history(previous, report):
    """Bounded observation history, not proof of strategy exhaustion.

    No raw provider output, query text, credentials or external AI response.
    Identical method/source sets accumulate counts without becoming distinct
    methods. The caller writes this only to its isolated operational report.
    """
    from source_registry import SOURCES
    require(isinstance(previous,dict) and isinstance(report,dict)
            and report.get("policy")=="RUNTIME_GAP_ADVISORY_SHADOW_ONLY"
            and report.get("external_ai_calls")==report.get("published")==0,
            "invalid observation history input")
    require(not previous or previous.get("policy")=="RUNTIME_RESEARCH_HISTORY_ONLY",
            "invalid history policy")
    old=previous.get("entries",{})
    require(isinstance(old,dict) and len(old)<=2000,"history bounds")
    entries={}
    for tid,record in old.items():
        require(isinstance(tid,str) and re.fullmatch(r"r:[0-9a-f]{20}",tid)
                and isinstance(record,dict) and set(record)=={"candidate_id","attempts","observations"}
                and isinstance(record["candidate_id"],str)
                and re.fullmatch(r"gap:[0-9a-f]{24}",record["candidate_id"])
                and type(record["attempts"]) is int and record["attempts"]>=1
                and isinstance(record["observations"],list) and 1<=len(record["observations"])<=8,
                "invalid stored history row")
        for item in record["observations"]:
            require(isinstance(item,dict) and {"method_id","source_ids","action","count"}<=set(item)
                    and set(item)<={"method_id","source_ids","action","count","reference_ids","reference_assessment"}
                    and item["method_id"] in {"EXISTING_DOMAIN_COLLECTOR","SCOPED_ALTERNATE_TEXT_SEARCH","SCOPED_REFERENCE_READ"}
                    and isinstance(item.get("reference_ids",[]),list) and len(item.get("reference_ids",[]))<=3
                    and all(isinstance(x,str) and re.fullmatch(r"(?:Q|page:)[1-9][0-9]{0,15}",x) for x in item.get("reference_ids",[]))
                    and isinstance(item["source_ids"],list) and len(item["source_ids"])<=32
                    and all(isinstance(s,str) and s in SOURCES for s in item["source_ids"])
                    and item["source_ids"]==sorted(set(item["source_ids"]))
                    and item["action"] in ("CHECK_INDEPENDENT_SCOPED_IDENTITY","REVIEW_CANDIDATE_EVIDENCE",
                                           "WAIT_PROVIDER_RECOVERY","DISCOVER_APPROVED_SOURCE","REVIEW_REFERENCE_CANDIDATES","REVIEW_IDENTITY_CANDIDATE","REFERENCE_SCOPE_UNRESOLVED")
                    and type(item["count"]) is int and item["count"]>=1,
                    "invalid stored observation")
            validate_reference_assessment(item.get("reference_assessment"),item["method_id"],item.get("reference_ids",[]))
        entries[tid]={"candidate_id":record["candidate_id"],"attempts":record["attempts"],
                      "observations":[{**o,"reference_ids":o.get("reference_ids",[]),"reference_assessment":o.get("reference_assessment")} for o in record["observations"]]}
    for row in report.get("rows",[]):
        tid=row["task_id"]
        cid=row["candidate_id"]
        require(re.fullmatch(r"r:[0-9a-f]{20}",tid) and re.fullmatch(r"gap:[0-9a-f]{24}",cid)
                and row.get("method_id") in {"EXISTING_DOMAIN_COLLECTOR","SCOPED_ALTERNATE_TEXT_SEARCH","SCOPED_REFERENCE_READ"}
                and row.get("claim_verified") is False and row.get("publication_authorized") is False,
                "invalid history observation identity")
        if tid not in entries:
            require(len(entries)<2000,"history capacity reached")
            entries[tid]={"candidate_id":cid,"attempts":0,"observations":[]}
        record=entries[tid]
        require(record["candidate_id"]==cid,"history identity mismatch")
        record["attempts"]+=1
        item={"method_id":row["method_id"],"source_ids":row["observed_source_ids"],"action":row["action"],"reference_ids":row.get("reference_ids",[]),
              "reference_assessment":validate_reference_assessment(row.get("reference_assessment"),row["method_id"],row.get("reference_ids",[]))}
        prior=next((o for o in record["observations"] if all(o[k]==v for k,v in item.items())),None)
        if prior:
            prior["count"]+=1
        else:
            record["observations"].append({**item,"count":1})
            record["observations"]=record["observations"][-8:]
    return {"policy":"RUNTIME_RESEARCH_HISTORY_ONLY","entries":entries,
            "tracked_tasks":len(entries),
            "distinct_methods":sum(len({o["method_id"] for o in r["observations"]}) for r in entries.values()),
            "gemini_ready":False,"publication_authorized":False,"external_ai_calls":0}




def plan_independent_identity_checks(tasks, history, *, limit=24):
    """Choose independent publisher leads; unconnected or unreviewed stays blocked.

    A different provider name is not proof of independence. Registry policy
    and adapter availability are necessary, not sufficient, for scoped evidence.
    """
    from source_registry import SOURCES, source_keys_for
    from source_independence_engine import SourceIndependenceEngine
    from universal_connector_manager import UniversalConnectorManager
    require(type(limit) is int and 1<=limit<=100,"invalid independent check limit")
    checked=update_runtime_history(history,{"policy":"RUNTIME_GAP_ADVISORY_SHADOW_ONLY",
                                            "external_ai_calls":0,"published":0,"rows":[]})
    out=[]
    family=SourceIndependenceEngine()
    for task in tasks[:limit]:
        if not isinstance(task,dict) or task.get("curator_approved_for_publication") is not False or not task.get("recognition_gap_key"):
            continue
        record=checked["entries"].get(task.get("task_id"))
        if not record or record["candidate_id"]!=task.get("candidate_id"): continue
        observations=record["observations"]
        reviewed=[o for o in observations if o["action"]=="REVIEW_IDENTITY_CANDIDATE"
                  and o.get("reference_assessment") and len(o["source_ids"])==1]
        if not reviewed: continue
        if any(o["action"]=="CHECK_INDEPENDENT_SCOPED_IDENTITY" for o in observations): continue
        current=reviewed[-1]
        prior=family.family(current["source_ids"][0])
        candidates=[]
        # These are registry publisher leads for identity research, not
        # authorization to read or reuse particular documents.
        for sid in ("unesco","open_data_tourism","vietnam_tourism_platform"):
            source=SOURCES.get(sid)
            if not source or family.family(sid)==prior: continue
            if not set(source.get("data_types",[]))&{"destination","heritage","poi","tourism","geography"}: continue
            connected=sid in UniversalConnectorManager.CONNECTED
            candidates.append({"source_id":sid,"source_family":family.family(sid),
                               "registry_policy":source["policy"],"connector_available":connected,
                               "state":"WAITING_SCOPED_ADAPTER_AND_ACCESS_REVIEW",
                               "read_authorized":False,"independence_verified":False})
        out.append({"task_id":task["task_id"],"candidate_id":record["candidate_id"],
                    "reference_source":current["source_ids"][0],
                    "reference_assessment":current["reference_assessment"],
                    "publisher_leads":candidates,"state":"INDEPENDENT_EVIDENCE_REQUIRED",
                    "identity_verified":False,"claim_verified":False,"publication_authorized":False})
    return {"policy":"INDEPENDENT_IDENTITY_PLAN_ONLY","rows":out,"planned_tasks":len(out),
            "independence_verified":0,"source_calls":0,"published":0}


def plan_reference_reads(tasks, history, *, limit=24):
    """Select previously discovered, unread reference IDs, not arbitrary URLs."""
    require(type(limit) is int and 1<=limit<=100,"invalid reference limit")
    checked=update_runtime_history(history,{"policy":"RUNTIME_GAP_ADVISORY_SHADOW_ONLY",
                                            "external_ai_calls":0,"published":0,"rows":[]})
    out=[]
    for task in tasks[:limit]:
        if not isinstance(task,dict) or task.get("curator_approved_for_publication") is not False or not task.get("recognition_gap_key"):
            continue
        record=checked["entries"].get(task.get("task_id"))
        if not record or record["candidate_id"]!=task.get("candidate_id"): continue
        observations=record["observations"]
        if any(o["action"] in {"REVIEW_CANDIDATE_EVIDENCE","CHECK_INDEPENDENT_SCOPED_IDENTITY","REVIEW_IDENTITY_CANDIDATE","WAIT_PROVIDER_RECOVERY"} for o in observations): continue
        read={(s,r) for o in observations if o["method_id"]=="SCOPED_REFERENCE_READ" for s in o["source_ids"] for r in o["reference_ids"]}
        for o in observations:
            if o["method_id"]!="SCOPED_ALTERNATE_TEXT_SEARCH" or o["action"]!="REVIEW_REFERENCE_CANDIDATES" or len(o["source_ids"])!=1: continue
            source=o["source_ids"][0]
            if source not in {"wikidata","wikipedia","wikivoyage"}: continue
            refs=[r for r in o["reference_ids"] if re.fullmatch(r"Q[1-9][0-9]{0,15}" if source=="wikidata" else r"page:[1-9][0-9]{0,15}",r) and (source,r) not in read]
            if refs:
                out.append({"task_id":task["task_id"],"source_id":source,"reference_id":refs[0],
                            "execution_authorized":False,"claim_verified":False,"publication_authorized":False})
                break
    return {"policy":"REFERENCE_READ_PLAN_ONLY","rows":out,"planned_reads":len(out),"source_calls":0,"published":0}


def plan_alternate_sources(tasks, history, *, limit=24):
    """Candidate-only source selection, not permission to fetch or publish.

    Select an untried registered text source for a public catalog gap after
    a reachable but unhelpful collector pass. Never interpret same-family
    sources as independent evidence. Do not retry failed providers here.
    """
    from source_registry import SOURCES, source_keys_for
    from source_independence_engine import SourceIndependenceEngine
    from universal_connector_manager import UniversalConnectorManager
    require(type(limit) is int and 1<=limit<=100,"invalid alternate limit")
    # Reuse the existing history validator without changing the input.
    checked=update_runtime_history(history,{"policy":"RUNTIME_GAP_ADVISORY_SHADOW_ONLY",
                                            "external_ai_calls":0,"published":0,"rows":[]})
    allowed={"wikipedia","wikidata","wikivoyage"}
    entries=checked["entries"]
    rows=[]
    families=SourceIndependenceEngine()
    for task in tasks[:limit]:
        if (not isinstance(task,dict) or task.get("curator_approved_for_publication") is not False
                or not task.get("recognition_gap_key")
                or task.get("domain") not in {"GENERAL","HISTORY","CULTURE","TOURISM","FOOD"}):
            continue
        tid=task.get("task_id")
        record=entries.get(tid)
        if not record or record["candidate_id"]!=task.get("candidate_id"):
            continue
        observations=record["observations"]
        # Exhaust the retained references before switching to another source.
        # A failed provider, possible identity match, or conflict requires review
        # rather than automatic alternate search. Never repeat a tried source.
        allowed_actions={"DISCOVER_APPROVED_SOURCE","REVIEW_REFERENCE_CANDIDATES","REFERENCE_SCOPE_UNRESOLVED"}
        if not observations or any(o["action"] not in allowed_actions for o in observations):
            continue
        found={(s,r) for o in observations
               if o["method_id"]=="SCOPED_ALTERNATE_TEXT_SEARCH"
               for s in o["source_ids"] for r in o["reference_ids"]}
        rejected={(s,r) for o in observations
                  if o["method_id"]=="SCOPED_REFERENCE_READ" and o["action"]=="REFERENCE_SCOPE_UNRESOLVED"
                  for s in o["source_ids"] for r in o["reference_ids"]}
        if found-rejected:
            continue
        tried={s for o in observations for s in o["source_ids"]}
        if not tried:
            continue
        domain=task["domain"]
        registry_domain="HISTORY" if domain=="GENERAL" else domain
        candidates=[s for s in source_keys_for(registry_domain) if s in allowed
                    and s in UniversalConnectorManager.CONNECTED
                    and SOURCES[s].get("policy")=="ALLOWED_AUTO"
                    and not SOURCES[s].get("requires_key")
                    and SOURCES[s].get("license") and SOURCES[s].get("attribution")
                    and s not in tried]
        prior_families={families.family(s) for s in tried}
        candidates.sort(key=lambda s:(families.family(s) in prior_families,
                                     -float(SOURCES[s].get("trust",0)),s))
        rows.append({"task_id":tid,"candidate_id":record["candidate_id"],
                     "status":"ALTERNATE_SOURCE_CANDIDATE" if candidates else "NO_UNTRIED_APPROVED_TEXT_SOURCE",
                     "source_id":candidates[0] if candidates else None,
                     "same_family_as_prior":families.family(candidates[0]) in prior_families if candidates else None,
                     "max_source_attempts":1 if candidates else 0,
                     "execution_authorized":False,"claim_verified":False,
                     "publication_authorized":False})
    return {"policy":"ALTERNATE_SOURCE_PLAN_ONLY","rows":rows,
            "planned_alternates":sum(r["source_id"] is not None for r in rows),
            "external_ai_calls":0,"source_calls":0,"published":0}

def test_alternate_source_plan():
    tid="r:"+"1"*20
    cid="gap:"+"2"*24
    task={"task_id":tid,"candidate_id":cid,"recognition_gap_key":cid+":history",
          "domain":"HISTORY","curator_approved_for_publication":False}
    def history(sources,action="DISCOVER_APPROVED_SOURCE"):
        return {"policy":"RUNTIME_RESEARCH_HISTORY_ONLY","entries":{tid:{
            "candidate_id":cid,"attempts":1,"observations":[{"method_id":"EXISTING_DOMAIN_COLLECTOR",
            "source_ids":sorted(sources),"action":action,"count":1}]}}}
    out=plan_alternate_sources([task],history(["wikipedia"]))
    assert out["planned_alternates"]==1
    row=out["rows"][0]
    assert row["source_id"]=="wikidata" and row["same_family_as_prior"] is True
    assert row["execution_authorized"] is False and not row["claim_verified"]
    assert plan_alternate_sources([task],history(["wikipedia","wikidata","wikivoyage"]))["planned_alternates"]==0
    assert not plan_alternate_sources([task],history(["wikipedia"],"WAIT_PROVIDER_RECOVERY"))["rows"]
    assert not plan_alternate_sources([{**task,"curator_approved_for_publication":True}],history(["wikipedia"]))["rows"]
    # Reference exhaustion is different from an unavailable provider.
    partial=history(["wikipedia"])
    obs=partial["entries"][tid]["observations"]
    obs.append({"method_id":"SCOPED_ALTERNATE_TEXT_SEARCH","source_ids":["wikipedia"],
                "action":"REVIEW_REFERENCE_CANDIDATES","count":1,"reference_ids":["page:900","page:11"]})
    partial["entries"][tid]["attempts"]=2
    assert not plan_alternate_sources([task],partial)["rows"]
    for i,ref in enumerate(("page:900","page:11"),start=1):
        obs.append({"method_id":"SCOPED_REFERENCE_READ","source_ids":["wikipedia"],
                    "action":"REFERENCE_SCOPE_UNRESOLVED","count":1,"reference_ids":[ref]})
        partial["entries"][tid]["attempts"]+=1
        if i==1:
            assert not plan_alternate_sources([task],partial)["rows"]
    resumed=plan_alternate_sources([task],partial)
    assert resumed["planned_alternates"]==1 and resumed["rows"][0]["source_id"]=="wikidata"
    assert resumed["rows"][0]["same_family_as_prior"] is True
    assert resumed["source_calls"]==resumed["published"]==0
    obs[-1]["action"]="WAIT_PROVIDER_RECOVERY"
    assert not plan_alternate_sources([task],partial)["rows"]
    print("Reference exhaustion fallback: PASS")
    print("Governed alternate source planning: PASS")


def test_runtime_gap_plan():
    tasks=[{"task_id":str(i),"candidate_id":"gap:"+str(i),
            "recognition_gap_key":"gap:"+str(i)+":history",
            "curator_approved_for_publication":False} for i in range(4)]
    data=[
        {"evidence":{"status":"CONFLICT","conflicts":[{}]}},
        {"evidence":{"status":"VERIFIED","selected":{"value":"candidate"}},
         "promotion":{"reason":"HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"}},
        {"evidence":{"status":"LIVE_UNAVAILABLE"},"fetch":{"sources":[{"ok":False}]}},
        {"evidence":{"status":"UNVERIFIED"},"fetch":{"sources":[{"ok":True}]}}
    ]
    execution={"collected":[{"task_id":str(i),"internet_pipeline":v} for i,v in enumerate(data)]
                 +[{"task_id":"unrelated","internet_pipeline":{"promotion":{"promoted":True}}}]}
    out=plan_runtime_gaps(tasks,execution)
    assert out["observed_results"]==4 and len(out["lanes"])==4
    assert out["external_ai_calls"]==out["additional_source_requests"]==0
    assert not out["gemini_ready"] and not out["execution_authorized"]
    assert all(r["claim_verified"] is False for r in out["rows"])
    unsafe={"collected":[{"task_id":"0","internet_pipeline":{"promotion":{"promoted":True}}}]}
    try: plan_runtime_gaps(tasks,unsafe)
    except ValueError: pass
    else: raise AssertionError("candidate publication accepted")
    print("Runtime public-gap shadow routing: PASS")


def self_test():
    import os
    from unittest.mock import patch
    def row(i, action, history=None):
        return {"work_id":"handoff:"+format(i,"024x"),"next_action":action,
                "history":history or [],"identity_verified":False,
                "claim_verified":False,"publication_authorized":False}
    def history(relevant=False):
        return [{"strategy":s,"metadata_leads":[{"entity_title_mention":relevant,
                    "claim_verified":False}]} for s in ("CROSSREF_BIBLIOGRAPHIC","CROSSREF_TITLE_ONLY")]
    state={"schema_version":1,"policy":"QA_CONTINUATION_HISTORY_ONLY",
           "verified_claims":0,"published":0,"rows":[
                row(1,"FIND_DIFFERENT_APPROVED_PROVIDER",history()),
                row(2,"REPLAN_SEARCH_QUERY_OR_PROVIDER",history()),
                row(3,"CHECK_ACCESS_TERMS_AND_CLAIM_SCOPE"),
                row(4,"CHECK_INDEPENDENT_SCOPED_IDENTITY"),
                row(5,"FIND_DIFFERENT_APPROVED_PROVIDER",history(True))]}
    with patch.dict(os.environ,{},clear=True):
        a=plan(state)
        assert len(a["requests"])==1 and len(a["requests"][0]["work_ids"])==2
        assert a["requests"][0]["authorization_status"]=="DISABLED"
        assert a["lanes"]["REVIEW_BEFORE_ADVISORY"]==1
        assert a["lanes"]["DOCUMENT_REVIEW"]==1 and a["lanes"]["AUTHORITATIVE_SOURCE"]==1
        assert a["external_ai_calls"]==a["verified_claims"]==a["published"]==0
        assert plan({**state,"rows":list(reversed(state["rows"]))})==a
        for invalid in ({**state,"published":1},
                        {**state,"rows":[state["rows"][0]]*2},
                        {**state,"rows":[{**state["rows"][0],"claim_verified":True}]},
                        {**state,"rows":[row(6,"UNRECOGNIZED")]}):
            try: plan(invalid)
            except ValueError: pass
            else: raise AssertionError("unsafe state accepted")
    test_runtime_gap_plan()
    test_alternate_source_plan()
    print("Research advisory planning contract: PASS")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--checkpoint",type=Path)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    if args.self_test:
        self_test()
        return
    require(args.checkpoint is not None and args.output is not None
            and args.checkpoint.resolve()!=args.output.resolve(),"distinct input and output required")
    require(args.checkpoint.stat().st_size<=1048576,"checkpoint size")
    raw=args.checkpoint.read_bytes()
    out=plan(json.loads(raw))
    out["checkpoint_sha256"]=hashlib.sha256(raw).hexdigest()
    args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in out.items() if k not in {"routes","requests"}},ensure_ascii=False))

if __name__=="__main__":
    main()
