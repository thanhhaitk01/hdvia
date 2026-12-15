"""Batch processing of sealed public synthetic Self-QA gaps in isolated QA.

Reuse the real evidence/validation/answer engines. Operational directories,
announcements, dated laws and warnings are reference-only inputs, not live
claims. A separate bounded Wikimedia batch may retrieve stable article
revision and section signals; it never changes the held operational tasks.
No production writes, automatic approval or paid models.
"""
import json
import os
import sys
import subprocess
import re
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from selfqa_research_queue import digest, json_bytes, require
from selfqa_feedback_loop import offline
from qa.selfqa_operational_handoff import operational_cases, plan
from qa.knowledge_coverage_diagnostic import FLAGS

MAX_STABLE_SUBJECTS=8
MAX_WIKI_CALLS=2

def retained(task):
    """Select exact-scope retained leads; group duplicate URLs per task."""
    from source_policy_review import classify_reference
    entity=task["entity_id"]
    result={}
    def add(url,kind):
        if not isinstance(url,str) or not url or len(url)>1500:
            return
        classification=classify_reference(url)["classification"]
        if classification=="REJECT_INVALID_LOCATOR":
            return
        row=result.setdefault(url,{"url":url,"kinds":[],"access_classification":classification})
        if kind not in row["kinds"]:
            row["kinds"].append(kind)
    for row in task.get("operational_change_references",[]):
        if row.get("entity_id")==entity and row.get("publication_authorized") is False:
            for url in row.get("source_urls",[]):
                add(url,"DATED_OPERATIONAL_REFERENCE")
    for row in task.get("event_reference_leads",[]):
        if row.get("entity_id")==entity and row.get("publication_authorized") is False:
            for url in row.get("source_urls",[]):
                add(url,"ANNOUNCEMENT_OR_SCHEDULE_REVIEW")
    for row in task.get("service_reference_leads",[]):
        if row.get("requested_entity_id")==entity and row.get("operation_verified") is False:
            add(row.get("url"),"DIRECTORY_FILTER_REQUIRED")
    if task.get("domain") in {"WEATHER","SAFETY","MARINE"}:
        # Reconstruct from the fixed official inventory, not caller-provided
        # URLs or provider data. This remains a local, reference-only handoff.
        from source_registry import official_weather_reference
        official=official_weather_reference(entity)
        for url in official["urls"]:
            add(url,"OFFICIAL_FORECAST_ACCESS_REVIEW")
        add(official["rss_directory"],"RSS_PERMISSION_REVIEW")
        station=official.get("station_reference")
        if station and station["scope_entity_id"]==entity:
            add(station["url"],"EXACT_STATION_ISSUE_TIME_REVIEW")
    if task.get("domain")=="SAFETY":
        for row in task.get("official_hazard_monitoring",{}).get("source_leads",[]):
            if row.get("live_connector_confirmed") is False:
                add(row.get("url"),"OFFICIAL_BULLETIN_ACCESS_REVIEW")
    return list(result.values())

class LocalCollector:
    def __init__(self,rows):
        self.rows=rows
    def collect(self,task,*,limit=5):
        # These are structured pointers, deliberately NOT comparable claims.
        return {"sources":[],"observations":[
            {"source":"retained_review","source_url":r["url"],"entity_id":task["entity_id"],
             "entity":task["entity"],"domain":task["domain"],"question":task["question"],
             "claim_key":task["question"],"confidence":0.0,
             "value":{"reference_only":True,"kinds":r["kinds"]}}
            for r in self.rows[:limit]],"execution_ok":False}

class NeverPromote:
    def promote(self,*args,**kwargs):
        raise AssertionError("Batch review cannot publish")

def process_operational(rows,engine):
    from internet_acquisition_pipeline import run
    from validation_brain import ValidationBrain
    from evidence_engine import EvidenceEngine
    from research_result_evaluator import ResearchResultEvaluator
    from self_qa_loop import evaluate_case
    outputs=[]
    distinct={}
    for row in rows:
        task=row.get("task")
        require(row.get("source_read_authorized") is False and row.get("execution_authorized") is False
                and row.get("publication_authorized") is False,"Unexpected operational authority")
        refs=[]
        state="HOLD_IDENTITY_REVIEW"
        evidence=None
        required=[]
        if task is not None:
            require(task.get("review_only") is True and task.get("source_read_authorized") is False
                    and task.get("execution_authorized") is False
                    and task.get("curator_approved_for_publication") is False,"Task hold mismatch")
            refs=retained(task)
            for ref in refs:
                distinct.setdefault(ref["url"],set()).add(row["case_id"])
            required=list((task.get("temporal_refresh_policy") or {}).get("required_fields") or [])
            if row["domain"]=="SAFETY":
                required=list((task.get("official_hazard_monitoring") or {}).get("required_fields") or [])
            result=run(task,LocalCollector(refs),ValidationBrain(),EvidenceEngine(),NeverPromote(),
                       source_limit=max(1,len(refs)))
            require(not result["promotion"].get("promoted") and result["evidence"]["status"]!="VERIFIED"
                    and not result["events"],"Unexpected local verification/publication")
            evidence=ResearchResultEvaluator().evaluate(task,result["evidence"],[],pipeline=result)
            state=("HOLD_DIRECTION_AND_APPROVED_ROUTER" if row["domain"]=="ROUTE" else
                   "HOLD_OFFICIAL_FORECAST_ACCESS_AND_FRESHNESS" if row["domain"]=="WEATHER" else
                   "HOLD_CURRENT_EXACT_EVIDENCE" if refs else "HOLD_SOURCE_DISCOVERY")
        answer=engine.answer(row["question"],allow_inline_research=False)
        check=evaluate_case(row["question"],row["domain"],answer)
        outputs.append({"case_id":row["case_id"],"domain":row["domain"],"subject":row["subject"],
                        "state":state,"reference_count":len(refs),"references":refs,
                        "required_fields":required,"research_evaluation":evidence,
                        "actual_answer_contract_pass":check["ok"],"answer_failures":check["failures"],
                        "data_status":answer.get("data_status"),"quality_gap_closed":False,
                        "publication_authorized":False,"external_calls":0})
    require(len(outputs)==len(rows) and len({r["case_id"] for r in outputs})==len(rows),"Incomplete batch")
    return {"cases_processed":len(outputs),"unique_reference_urls":len(distinct),
            "reference_case_associations":sum(map(len,distinct.values())),
            "states":dict(Counter(r["state"] for r in outputs)),
            "by_domain":dict(Counter(r["domain"] for r in outputs)),
            "actual_answer_retests":len(outputs),"verified_claims":0,"published":0,
            "quality_gaps_closed":0,"external_calls":0,"cases":outputs}

def attach_integrated_route_results(operational, rows, integrated, *, target, report_sha):
    """Join actual same-run diagnostics to the held operational inventory.

    Reuse the result, not the provider request or an inferred permission.
    The digest is an integrity check in the isolated runner, not an external
    trust anchor or proof of safe/current driving conditions.
    """
    from knowledge_integrity import record_bytes, content_digest
    from qa.integrated_internet_qa import POLICY
    require(integrated.get("policy")==POLICY
            and integrated.get("target_sha")==target
            and integrated.get("selfqa_report_sha256")==report_sha
            and integrated.get("publication_authorized") is False
            and integrated.get("formal_acceptance") is False,
            "Integrated route report scope mismatch")
    if os.environ.get("GITHUB_RUN_ID"):
        require(str(integrated.get("run_id"))==os.environ["GITHUB_RUN_ID"],
                "Integrated report run mismatch")
    receipt=integrated.get("integrity_receipt") or {}
    binding=receipt.get("binding") or {}
    payload={k:v for k,v in integrated.items() if k!="integrity_receipt"}
    require(binding.get("target_sha")==target
            and binding.get("report_sha256")==content_digest(record_bytes(payload))
            and receipt.get("publication_authorized") is False,
            "Integrated route report digest mismatch")
    inventory={r["case_id"]:r for r in rows}
    results=integrated.get("route_gap_retest",{}).get("results",[])
    require(isinstance(results,list) and len(results)<=4,"Unbounded route retest")
    matched={}
    for result in results:
        cid=result.get("case_id")
        original=inventory.get(cid)
        require(original is not None and cid not in matched
                and original["domain"]=="ROUTE"
                and original["subject"]==result.get("subject")
                and original["question"]==result.get("question")
                and result.get("publication_authorized") is False,
                "Route diagnostic identity mismatch")
        calls=result.get("http_receipts") or []
        live=any(c.get("provider")=="osrm" and c.get("ok") is True
                 and c.get("http_status")==200 for c in calls)
        require(result.get("provider_live") is live,"Route provider receipt mismatch")
        state=("LIVE_ROUTE_CONTRACT_REVIEW_REQUIRED" if live and result.get("contract_pass") is True
               else "LIVE_ROUTE_GAP_REMAINS" if live else "ROUTE_PROVIDER_UNAVAILABLE")
        matched[cid]={"state":state,"provider_live":live,
                      "contract_pass":live and result.get("contract_pass") is True,
                      "route_state":result.get("state"),
                      "route_option_count":result.get("route_option_count"),
                      "failures":result.get("failures"),
                      "source_run_id":integrated["run_id"],
                      "traffic_verified":False,"weather_safety_verified":False,
                      "quality_gap_closed":False,"publication_authorized":False}
    for row in operational["cases"]:
        if row["case_id"] in matched:
            row["integrated_route_retest"]=matched[row["case_id"]]
    return {"matched_cases":len(matched),
            "live_route_cases":sum(r["provider_live"] for r in matched.values()),
            "live_contract_pass":sum(r["contract_pass"] for r in matched.values()),
            "states":dict(Counter(r["state"] for r in matched.values())),
            "external_calls":0,"quality_gaps_closed":0,
            "formal_score_delta":0,"publication_authorized":False}


def stable_subjects(report,recognize):
    """Only exact local geographic identities from sealed stable QA cases."""
    selected={}
    for row in report["failures"]:
        if row.get("expected_domain")!="ARCHITECTURE" or row.get("ok") is not False:
            continue
        name=row.get("entity_name")
        if not isinstance(name,str) or not 0<len(name)<=120 or any(c in name for c in "|\r\n"):
            continue
        rec=recognize(name)
        entities=rec.get("entities",[])
        if (len(entities)!=1 or rec.get("ambiguities") or rec.get("unresolved_specific")
                or entities[0].get("name")!=name or not entities[0].get("is_geographic")
                or entities[0].get("recognition_status")=="PENDING_OFFICIAL_RECONCILIATION"):
            continue
        eid=entities[0].get("entity_id")
        if isinstance(eid,str) and eid:
            selected[eid]=name
    return [{"entity_id":k,"name":v} for k,v in sorted(selected.items())][:MAX_STABLE_SUBJECTS]

def read_stable_batch(subjects,*,reader=None):
    """At most two batched Wikimedia reads; store section digests, not article text."""
    from source_registry import free_reference_access,get_source
    from provider_budget import provider_budget
    from qa.persona_live_research import section_signals
    from knowledge_recognition import normalize
    require(len(subjects)<=MAX_STABLE_SUBJECTS and len({r["entity_id"] for r in subjects})==len(subjects),
            "Invalid stable batch")
    if not subjects:
        return {"subjects":0,"external_calls":0,"rows":[],"state":"NO_EXACT_SUBJECTS"}
    if free_reference_access("wikipedia")!="FREE_REFERENCE_CANDIDATE":
        return {"subjects":len(subjects),"external_calls":0,"rows":[],"state":"SOURCE_POLICY_HOLD"}
    if reader is None:
        from public_apis import PublicProvider
        source=get_source("wikipedia")
        provider=PublicProvider("wikipedia",source["base_url"].removesuffix("/w/api.php"),source["attribution"])
        def reader(params):
            return provider.get("/w/api.php",params,timeout=8,max_attempts=1,follow_redirects=False)
    require(all(isinstance(r.get("name"),str) and 0<len(r["name"])<=120
                and not any(ch in r["name"] for ch in "|\r\n")
                and isinstance(r.get("entity_id"),str) and bool(r["entity_id"]) for r in subjects),
            "Invalid public subject")
    rows=[]
    calls=0
    state="REFERENCE_REVIEW_REQUIRED"
    with provider_budget(20):
        for start in range(0,len(subjects),4):
            batch=subjects[start:start+4]
            require(calls<MAX_WIKI_CALLS,"Live budget exceeded")
            result=reader({"action":"query","titles":"|".join(r["name"] for r in batch),
                           "prop":"info|pageprops|revisions","rvprop":"ids|content","rvslots":"main",
                           "format":"json","formatversion":2,"maxlag":5})
            calls+=1
            data=result.get("data")
            pages=(data.get("query") or {}).get("pages") if isinstance(data,dict) else None
            if result.get("ok") is not True or not isinstance(pages,list) or data.get("error"):
                state="PROVIDER_UNAVAILABLE_OR_THROTTLED"
                break
            for subject in batch:
                exact=[r for r in pages if isinstance(r,dict) and "missing" not in r
                       and isinstance(r.get("pageprops",{}),dict)
                       and "disambiguation" not in r.get("pageprops",{})
                       and normalize(r.get("title"))==normalize(subject["name"])]
                if len(exact)!=1:
                    rows.append({**subject,"state":"HOLD_REFERENCE_IDENTITY"})
                    continue
                page=exact[0]
                revisions=page.get("revisions")
                rev=revisions[0] if isinstance(revisions,list) and revisions and isinstance(revisions[0],dict) else {}
                slot=(rev.get("slots") or {}).get("main") or {}
                body=slot.get("content") if isinstance(slot,dict) else None
                rid=rev.get("revid")
                if type(rid) is not int or rid<=0 or not isinstance(body,str) or len(body)>500000:
                    rows.append({**subject,"state":"HOLD_REVISION_OR_SIZE"})
                    continue
                signals=section_signals(body,"ARCHITECTURE")
                qid=page.get("pageprops",{}).get("wikibase_item")
                qid=qid if isinstance(qid,str) and re.fullmatch(r"Q[1-9][0-9]{0,15}",qid) else None
                rows.append({**subject,"state":"HOLD_CLAIM_REVIEW" if signals else "HOLD_TOPIC_SECTION_MISSING",
                             "source_url":"https://vi.wikipedia.org/w/index.php?oldid="+str(rid),
                             "revision":rid,"section_signals":signals,"provider_qid_lead":qid})
    return {"subjects":len(subjects),"external_calls":calls,"rows":rows,"state":state,
            "claim_verified":False,"publication_authorized":False}

def media_subjects(report,recognize):
    """Use only exact public subjects requested by the sealed media gap set."""
    found={}
    for row in report["failures"]:
        if row.get("expected_domain")!="MEDIA" or row.get("ok") is not False:
            continue
        name=row.get("entity_name")
        if not isinstance(name,str) or not 0<len(name)<=120 or any(ch in name for ch in "|\r\n"):
            continue
        rec=recognize(name)
        entities=rec.get("entities",[])
        if (len(entities)!=1 or rec.get("ambiguities") or rec.get("unresolved_specific")
                or entities[0].get("name")!=name or not entities[0].get("is_geographic")
                or entities[0].get("recognition_status")=="PENDING_OFFICIAL_RECONCILIATION"):
            continue
        eid=entities[0].get("entity_id")
        if isinstance(eid,str) and eid:
            found[eid]=name
    return found


def cross_media_batch(stable_receipt,requested,*,reader=None,link_reader=None):
    """One exact-title metadata cross-check, then existing two-call media lane.

    Wikimedia-family agreement is only a provider-QID lead. It is not
    independent proof of geographic identity or visual correctness.
    Reuse the previous article response; never issue one call per image.
    """
    from source_registry import free_reference_access,get_source
    from provider_budget import provider_budget
    from qa.selfqa_full_execution import read_media_links
    eligible={}
    for row in stable_receipt.get("rows",[]):
        eid,name,qid=row.get("entity_id"),row.get("name"),row.get("provider_qid_lead")
        if (eid in requested and requested[eid]==name and isinstance(name,str)
                and 0<len(name)<=120 and not any(ch in name for ch in "|\r\n")
                and isinstance(qid,str) and re.fullmatch(r"Q[1-9][0-9]{0,15}",qid)):
            require(name not in eligible,"Duplicate subject name")
            eligible[name]={"entity_id":eid,"qid":qid}
    require(len(eligible)<=MAX_STABLE_SUBJECTS,"Media cross-check limit")
    output={"subjects":len(eligible),"matched_provider_ids":0,"media_candidates":0,
            "external_calls":0,"rows":[],"state":"NO_SHARED_EXACT_SUBJECTS",
            "identity_verified":False,"pixel_verified":False,"publication_authorized":False}
    if not eligible:
        return output
    if free_reference_access("wikivoyage")!="FREE_REFERENCE_CANDIDATE":
        return {**output,"state":"SOURCE_POLICY_HOLD"}
    if reader is None:
        from public_apis import PublicProvider
        src=get_source("wikivoyage")
        provider=PublicProvider("wikivoyage",src["base_url"].removesuffix("/w/api.php"),src["attribution"])
        def reader(params):
            return provider.get("/w/api.php",params,timeout=8,max_attempts=1,follow_redirects=False)
    with provider_budget(26):
        result=reader({"action":"query","titles":"|".join(sorted(eligible)),
                       "prop":"info|pageprops","format":"json","formatversion":2,"maxlag":5})
        output["external_calls"]=1
        raw=result.get("data")
        pages=(raw.get("query") or {}).get("pages") if isinstance(raw,dict) else None
        if result.get("ok") is not True or not isinstance(pages,list) or raw.get("error"):
            return {**output,"state":"CROSS_REFERENCE_UNAVAILABLE"}
        matched={}
        for name,info in eligible.items():
            exact=[p for p in pages if isinstance(p,dict) and p.get("title")==name
                   and "missing" not in p and isinstance(p.get("pageprops",{}),dict)
                   and "disambiguation" not in p.get("pageprops",{})]
            if len(exact)==1 and exact[0].get("pageprops",{}).get("wikibase_item")==info["qid"]:
                matched[name]=info["qid"]
        output["matched_provider_ids"]=len(matched)
        if not matched:
            return {**output,"state":"HOLD_PROVIDER_ID_RECONCILIATION"}
        links,calls,stop=read_media_links(matched,reader=link_reader)
        require(type(calls) is int and 0<=calls<=2,"Media lookup budget exceeded")
        output["external_calls"]+=calls
    output["state"]=stop or "HOLD_PIXEL_IDENTITY_AND_RECENCY"
    for name,info in eligible.items():
        images=links.get(name,[]) if name in matched else []
        output["rows"].append({"entity_id":info["entity_id"],"subject":name,
                               "provider_qid_lead":info["qid"],
                               "provider_id_agrees":name in matched,
                               "identity_verified":False,"publication_authorized":False,
                               "candidates":images})
    output["media_candidates"]=sum(len(r["candidates"]) for r in output["rows"])
    return output


def main():
    target=os.environ["SELFQA_TARGET_SHA"]
    raw=Path("qa-results/selfqa-handoff.json").read_bytes()
    require(digest(raw)==os.environ["HANDOFF_SHA"],"Handoff digest mismatch")
    require(target==subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"Checkout mismatch")
    report_raw=Path("data/self_qa/latest_report.json").read_bytes()
    report=json.loads(report_raw)
    cases=operational_cases(json.loads(raw),report_raw,target)
    from research_brain import ResearchBrain
    from knowledge_recognition import recognize
    from conversation_engine import ConversationIntelligenceEngine
    with offline(),patch.dict(os.environ,FLAGS):
        rows=plan(cases,recognize,ResearchBrain())
        result=process_operational(rows,ConversationIntelligenceEngine())
        stable=stable_subjects(report,recognize)
        media_requested=media_subjects(report,recognize)
    integrated_path=Path("qa-results/persona-live-research.json")
    if integrated_path.is_file():
        result["integrated_route_handoff"]=attach_integrated_route_results(
            result,rows,json.loads(integrated_path.read_text(encoding="utf-8")),
            target=target,report_sha=digest(report_raw))
    else:
        result["integrated_route_handoff"]={"state":"NO_SAME_RUN_INTEGRATED_REPORT",
                                            "external_calls":0,"quality_gaps_closed":0}
    live={"subjects":len(stable),"external_calls":0,"rows":[],"state":"NOT_REQUESTED"}
    media={"subjects":len(media_requested),"external_calls":0,"rows":[],"state":"NOT_REQUESTED"}
    from datetime import datetime,timezone
    from qa.selfqa_batch_checkpoint import load_previous,retry_due
    clock=datetime.now(timezone.utc)
    checkpoint=None
    restored,replay_state=load_previous(stable,media_requested,now=clock)
    prior_digest=None
    if restored is not None:
        live,media,checkpoint,prior_digest=restored
    if "--live-reference" in sys.argv or "--resume-due" in sys.argv:
        require(os.getenv("GITHUB_ACTIONS")=="true" and os.getenv("GITHUB_REPOSITORY")=="thanhhaitk01/hdvia"
                and os.getenv("GITHUB_EVENT_NAME")=="pull_request" and os.getenv("GITHUB_RUN_ATTEMPT")=="1"
                and os.getenv("HDVIA_AUTOMATION_STOP","0")=="0","Live reference QA not authorized")
        if "--live-reference" in sys.argv and replay_state=="NO_PREVIOUS_SELECTION":
            live=read_stable_batch(stable)
            if live["state"]=="REFERENCE_REVIEW_REQUIRED":
                media=cross_media_batch(live,media_requested)
            checkpoint={"origin_sha":target,"origin_run_id":int(os.environ["GITHUB_RUN_ID"]),
                        "last_attempt_at":clock.isoformat(),"legacy_timestamp_unknown":False}
        elif restored is not None and retry_due(media,checkpoint,now=clock):
            # Retry only the failed downstream lane after a full-day cooldown.
            # Never repeat article or cross-provider title requests in this pass.
            from qa.selfqa_full_execution import read_media_links
            matched={r["subject"]:r["provider_qid_lead"] for r in media["rows"] if r["provider_id_agrees"]}
            links,calls,stop=read_media_links(matched)
            require(type(calls) is int and 0<=calls<=2,"Media retry budget")
            for row in media["rows"]:
                row["candidates"]=links.get(row["subject"],[]) if row["provider_id_agrees"] else []
            media.update(external_calls=calls,media_candidates=sum(len(r["candidates"]) for r in media["rows"]),
                         state=stop or "HOLD_PIXEL_IDENTITY_AND_RECENCY")
            checkpoint.update(last_attempt_at=clock.isoformat(),legacy_timestamp_unknown=False)
            replay_state="RESUMED_DOWNSTREAM_ONLY"
        elif restored is not None:
            replay_state="RETAINED_NO_LIVE_REPLAY"
    if restored is None and replay_state=="HOLD_PREVIOUS_REFERENCE_RECEIPT":
        # An absent/corrupt chosen predecessor must not become a fresh
        # checkpoint on the next CI run. Keep the hold explicit.
        live["state"]="HOLD_PREVIOUS_REFERENCE_RECEIPT"
        media["state"]="HOLD_PREVIOUS_REFERENCE_RECEIPT"
    output={"policy":"ISOLATED_BATCH_EXECUTION_REFERENCE_ONLY","target_sha":target,
            "report_sha256":digest(report_raw),"operational":result,"stable_reference":live,"media_reference":media,
            "reference_checkpoint":checkpoint,"reference_replay":{"state":replay_state,"prior_artifact_sha256":prior_digest},
            "production_writes":0,"paid_ai_calls":0,"score_delta":0,"formal_acceptance":"LOCKED"}
    Path("qa-results/selfqa-batch-execution.json").write_bytes(json_bytes(output))
    print("SELFQA_BATCH_EXECUTION "+json.dumps({**output,
        "operational":{k:v for k,v in result.items() if k!="cases"},
        "stable_reference":{k:v for k,v in live.items() if k!="rows"},
        "media_reference":{k:v for k,v in media.items() if k!="rows"}},ensure_ascii=False))

if __name__=="__main__":
    main()
