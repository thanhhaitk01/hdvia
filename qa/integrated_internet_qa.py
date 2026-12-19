"""Guarded integrated Internet QA for the expanded public persona question bank.

Use the real query planner, research brain, collector, evidence/validation,
memory and conversation engine in one flow. Live HTTP receipts only; no
offline score, fabricated provider responses or production publication.
A bounded batch is not full bank acceptance.
"""
import json,os,re,tempfile,threading,time,math
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from qa.rotating_knowledge_qa import pool,digest
from qa.persona_progress import PREVIOUS,previous_entries
from source_registry import free_reference_access
from provider_budget import provider_budget

POLICY="INTEGRATED_INTERNET_QA_REVIEW_ONLY"
MAX_CASES=6
MAX_HTTP_CALLS=13
SOURCE_CAP=2
# These exact read-only public endpoints have existing QA use. This does not
# grant permission for commercial deployment or arbitrary publisher scraping.
HOSTS={
 "vi.wikipedia.org","www.wikidata.org","commons.wikimedia.org",
 "vi.wikivoyage.org","api.open-meteo.com","geocoding-api.open-meteo.com",
 "router.project-osrm.org","api.sunrise-sunset.org","api.openverse.org","api.crossref.org"
}
def reference_selection(task, case, transport, can_collect):
    """Rank only existing permitted connectors; report every hold explicitly.

    Prefer a different eligible publisher family, not another host in the
    same family. Retained official material and unapproved live access are
    distinct. Selection does not grant access, verify facts or publish.
    """
    from urllib.parse import urlsplit
    from source_registry import SOURCES, alternative_reference_plan
    from source_independence_engine import SourceIndependenceEngine
    from qa.persona_live_research import THEMES
    family=SourceIndependenceEngine().family
    blocked={str(x).lower() for x in transport.blocked_families}
    usage=Counter(family(r["provider"]) for r in transport.calls)
    domain=case["domain"]
    thematic=case["scope"]=="PROVINCE" and domain in THEMES
    preference=({"openverse":0,"wikimedia_commons":1,"wikidata":2}
                if domain=="MEDIA" else
                {"wikipedia":0,"wikidata":1,"wikivoyage":2} if thematic else {})
    candidates=[]; held=[]
    for index,source in enumerate(dict.fromkeys(task["sources"])):
        meta=SOURCES.get(source,{})
        host=urlsplit(meta.get("base_url","")).hostname
        lineage=family(source)
        media_only=(source=="openverse" and domain=="MEDIA"
                    and meta.get("base_url")=="https://api.openverse.org/v1/images/"
                    and meta.get("policy")=="ALLOWED_AUTO")
        access=free_reference_access(source)
        if lineage in blocked or host in blocked:
            reason="PROVIDER_FAMILY_HELD"
        elif not can_collect(source):
            reason="NO_IMPLEMENTED_CONNECTOR"
        elif not media_only and access!="FREE_REFERENCE_CANDIDATE":
            reason=access
        elif host not in HOSTS:
            reason="QA_HOST_NOT_PERMITTED"
        elif source=="openverse" and (not media_only or usage[lineage]):
            reason="MEDIA_REFERENCE_SCOPE_OR_RUN_CAP"
        elif len(transport.calls)>=MAX_HTTP_CALLS:
            reason="HTTP_RUN_CAP"
        else:
            candidates.append((usage[lineage],preference.get(source,10),index,source,lineage))
            continue
        # Preserve the primary decision for historic comparisons, but expose
        # simultaneous access/connector blocks for an actionable repair plan.
        held.append({"source":source,"family":lineage,"reason":reason,
                     "connector_available":bool(can_collect(source)),
                     "access_state":"FREE_MEDIA_REFERENCE_CANDIDATE" if media_only else access})
    ranked=sorted(candidates)
    selected=[]; families=set()
    for _,_,_,source,lineage in ranked:
        if lineage in families:
            held.append({"source":source,"family":lineage,"reason":"SAME_FAMILY_NOT_INDEPENDENT"})
        elif len(selected)>=SOURCE_CAP:
            held.append({"source":source,"family":lineage,"reason":"CASE_SOURCE_CAP"})
        else:
            selected.append(source); families.add(lineage)
    # The existing special media and article collectors have intentionally
    # narrower one-source contracts. Do not silently widen those contracts.
    media_lane=bool(selected and selected[0]=="openverse")
    article_lane=bool(selected and selected[0]=="wikipedia" and thematic)
    if media_lane or article_lane:
        held.extend({"source":s,"family":family(s),"reason":"SPECIALIZED_SINGLE_SOURCE_CONTRACT"} for s in selected[1:])
        selected=selected[:1]
    alternatives=alternative_reference_plan(task,blocked_families=transport.blocked_families)
    retained=task.get("official_authority_review") or {}
    return {"selected_sources":selected,"selected_families":sorted({family(s) for s in selected}),
            "eligible_families":sorted({r[4] for r in candidates}),
            "held_sources":held,"article_lane":article_lane,"media_lane":media_lane,
            "retained_official_metadata_count":retained.get("accepted_metadata_count",0),
            "retained_candidate_metadata_count":retained.get("retained_candidate_metadata_count",0),
            "official_and_independent_reference_plan":alternatives,
            "live_source_diversity":"MULTIPLE_ELIGIBLE_FAMILIES" if len({r[4] for r in candidates})>1
                else "SINGLE_ELIGIBLE_FAMILY" if candidates else "NO_ELIGIBLE_FAMILY",
            "claim_verified":False,"publication_authorized":False}


def source_hold_inventory(cases):
    """Count actual unique source/reason pairs, not repeated case occurrences."""
    counts=Counter()
    domains={}
    missing_eligible=set()
    missing_policy=set()
    for case in cases:
        for hold in (case.get("source_selection") or {}).get("held_sources",[]):
            key=(hold["source"],hold["reason"])
            counts[key]+=1
            domains.setdefault(key,set()).add(case.get("domain","UNKNOWN"))
            if hold.get("connector_available") is False:
                if hold.get("access_state") in {"FREE_REFERENCE_CANDIDATE","FREE_MEDIA_REFERENCE_CANDIDATE"}:
                    missing_eligible.add(hold["source"])
                elif isinstance(hold.get("access_state"),str):
                    missing_policy.add(hold["source"])
    rows=[{"source":source,"reason":reason,"occurrences":count,
           "domains":sorted(domains[(source,reason)])}
          for (source,reason),count in sorted(counts.items())]
    by_reason={}
    for row in rows:
        by_reason.setdefault(row["reason"],set()).add(row["source"])
    return {"unique_sources":len({row["source"] for row in rows}),
            "unique_sources_by_reason":{reason:len(ids) for reason,ids in sorted(by_reason.items())},
            "connector_candidates_without_access_hold":sorted(missing_eligible-missing_policy),
            "missing_connector_and_access_review":sorted(missing_policy),
            "rows":rows,"additional_http_calls":0,"publication_authorized":False}


def quality_batch(rows,entries,run_number,*,migration_retest=False):
    """Reserve one existing failed case per role for real regression retests.

    Keep the same total case and HTTP caps. Do not mark an old case fixed
    unless the real answer is evaluated again; avoid permanently testing only
    new subjects while existing gaps remain unresolved.
    """
    if migration_retest:
        return choose(rows,entries,retest_unresolved=True)
    fresh=choose(rows,entries)
    selected=[]
    for role in ("GUIDE","TRAVELER"):
        unresolved=sorted((r for r in rows if r["role"]==role
                           and r["case_id"] in entries
                           and entries[r["case_id"]].get("contract_pass") is not True),
                          key=lambda r:r["case_id"])
        if unresolved:
            selected.append(unresolved[(run_number-1)%len(unresolved)])
        capacity=MAX_CASES//2-sum(r["role"]==role for r in selected)
        for row in fresh:
            if capacity<=0:
                break
            if row["role"]==role and row["case_id"] not in {x["case_id"] for x in selected}:
                selected.append(row)
                capacity-=1
    return selected[:MAX_CASES]


def choose(rows,entries,*,retest_unresolved=False):
    if retest_unresolved:
        # One migration retest of the exact unresolved previous cohort.
        # Subsequent cycles expand coverage instead of repeating forever.
        retry=[r for r in rows if r["case_id"] in entries and
               entries[r["case_id"]].get("contract_pass") is not True]
        if retry:
            selected=[]
            for role in ("GUIDE","TRAVELER"):
                selected.extend(sorted((r for r in retry if r["role"]==role),
                                       key=lambda r:r["case_id"])[:MAX_CASES//2])
            return selected
    counts=Counter(r["domain"] for r in rows if r["case_id"] in entries)
    geographic=lambda r: str(r["province_code"]) if r["scope"]=="PROVINCE" else "NATIONAL"
    visited=Counter(geographic(r) for r in rows if r["case_id"] in entries)
    live=Counter(geographic(r) for r in rows if entries.get(r["case_id"],{}).get("live") is True)
    out=[]
    batch_places=set()
    for role in ("GUIDE","TRAVELER"):
        available=[r for r in rows if r["role"]==role and r["case_id"] not in entries]
        for _ in range(MAX_CASES//2):
            if not available:break
            # First distribute opportunities across geographic scopes, then
            # favor those with fewer successful reads and under-tested domains.
            # Keep historical visits distinct from successful online evidence.
            row=min(available,key=lambda r:(visited[geographic(r)],geographic(r) in batch_places,
                                          live[geographic(r)],counts[r["domain"]],r["case_id"]))
            available.remove(row);out.append(row)
            counts[row["domain"]]+=1
            visited[geographic(row)]+=1
            batch_places.add(geographic(row))
    return out


def national_coverage(rows, entries):
    """Report historical visits and live outcomes separately, including zeroes."""
    coverage={}
    for row in rows:
        if row["scope"]!="PROVINCE":
            continue
        code=str(row["province_code"])
        item=coverage.setdefault(code,{"subject":row["subject"],"total":0,
                                      "visited":0,"live":0,"contract_pass":0})
        item["total"]+=1
        previous=entries.get(row["case_id"])
        if previous is not None:
            item["visited"]+=1
            if previous.get("live") is True:
                item["live"]+=1
                item["contract_pass"]+=int(previous.get("contract_pass") is True)
    return {"provinces_total":len(coverage),
            "provinces_visited":sum(v["visited"]>0 for v in coverage.values()),
            "provinces_live":sum(v["live"]>0 for v in coverage.values()),
            "provinces_contract_pass":sum(v["contract_pass"]>0 for v in coverage.values()),
            "by_province":dict(sorted(coverage.items()))}


def answer_evidence_diagnostics(case, answer):
    """Independent current-answer audit; a successful HTTP call is not a claim."""
    eid="adm:"+str(case["province_code"]) if case["scope"]=="PROVINCE" else None
    entities=[r for k in ("subjects","places") for r in (answer.get(k) or [])
              if isinstance(r,dict)]
    ids={r.get("entity_id") for r in entities if r.get("entity_id")}
    evidence=[r for r in (answer.get("knowledge_evidence") or []) if isinstance(r,dict)]
    from knowledge_claims import public_source_url
    exact=[r for r in evidence if eid and r.get("entity_id")==eid
           and r.get("status")=="VERIFIED" and r.get("claim_ids")
           and any(public_source_url(url) for url in (r.get("source_urls") or []))]
    gaps=bool(answer.get("answer_scope_gaps"))
    cognition=answer.get("cognition")
    incomplete=isinstance(cognition,dict) and cognition.get("complete") is False
    return {"exact_province_identity":None if eid is None else eid in ids,
            "explicit_exact_claim_records":len(exact),
            "answer_status":answer.get("data_status"),"reported_scope_gap":gaps,
            "reported_cognition_incomplete":incomplete,
            "exact_claim_support_signal":bool(eid and eid in ids and exact
                and not gaps and not incomplete and answer.get("data_status")=="VERIFIED"),
            "human_review_required":True,"publication_authorized":False}


def prior(rows,number):
    sha=os.environ.get("HDVIA_PERSONA_PREVIOUS_SHA","")
    num=os.environ.get("HDVIA_PERSONA_PREVIOUS_NUMBER","")
    rid=os.environ.get("HDVIA_PERSONA_PREVIOUS_ID","")
    if not (sha or num or rid):return {},0,False
    if not re.fullmatch(r"[0-9a-f]{40}",sha) or not num.isdecimal() or not rid.isdecimal() or not 0<int(num)<number or int(rid)<=0:
        raise ValueError("Invalid previous run")
    if not PREVIOUS.is_file() or PREVIOUS.stat().st_size>8_000_000:
        raise ValueError("Missing bounded prior receipt")
    doc=json.loads(PREVIOUS.read_text(encoding="utf8"))
    bank={r["case_id"]:r for r in rows}
    if doc.get("policy")=="BOUNDED_LIVE_REFERENCE_RESEARCH_ONLY":
        return {},len(previous_entries(doc,bank,sha,int(num),int(rid))),False
    if (doc.get("policy")!=POLICY or doc.get("target_sha")!=sha
            or doc.get("run_number")!=int(num) or doc.get("run_id")!=int(rid)
            or doc.get("pool_sha256")!=digest(rows) or doc.get("production_writes")!=0
            or doc.get("publication_authorized") is not False):
        raise ValueError("Integrated receipt mismatch")
    entries=doc.get("entries")
    if not isinstance(entries,dict) or len(entries)>len(bank) or not set(entries)<=set(bank):
        raise ValueError("Invalid integrated coverage")
    for cid,r in entries.items():
        if not isinstance(r,dict) or r.get("status") not in {"LIVE_REVIEW_REQUIRED","HOLD_NO_LIVE_SOURCE","ERROR"}:
            raise ValueError("Invalid integrated entry")
        if type(r.get("live")) is not bool or (r["live"] and r["status"]!="LIVE_REVIEW_REQUIRED"):
            raise ValueError("Invalid live status")
        if r.get("contract_pass") not in (True,False,None) or (not r["live"] and r.get("contract_pass") is not None):
            raise ValueError("Invalid score")
    legacy=doc.get("legacy_reference_attempts",0)
    if type(legacy) is not int or not 0<=legacy<=len(bank):raise ValueError("Invalid historical count")
    return entries,legacy,doc.get("article_review_revision")!=2

class LiveTransport:
    """Observe and cap the real PublicProvider transport; never synthesize success."""
    def __init__(self,original):
        self.original=original;self.calls=[];self.stopped=False
        self.lock=threading.RLock()
        self.blocked_families=set()
        self.deferred_calls=0
        self.local_only=False
        self.stage_limit=MAX_HTTP_CALLS
        self.latency_samples=[]

    @contextmanager
    def stage_budget(self, additional):
        # Absolute total cap still applies. Unused stage capacity is available
        # to the next stage. The lock makes the cap visible to journey workers.
        if type(additional) is not int or not 0<=additional<=MAX_HTTP_CALLS:
            raise ValueError("Invalid stage budget")
        with self.lock:
            previous=self.stage_limit
            self.stage_limit=min(previous,MAX_HTTP_CALLS,len(self.calls)+additional)
        try:
            yield
        finally:
            with self.lock:
                self.stage_limit=previous
    def get(self,provider,path="",params=None,**kw):
        # Journey workers may call concurrently. Keep the existing global
        # request allowance and stop-on-refusal atomic across the workers.
        started=time.perf_counter()
        with self.lock:
            acquired=time.perf_counter()
            before=len(self.calls)
            response=self._get(provider,path,params,**kw)
            if len(self.calls)>before:
                finished=time.perf_counter()
                self.latency_samples.append({"provider":provider.name,
                    "lock_wait_ms":round((acquired-started)*1000,3),
                    "transport_ms":round((finished-acquired)*1000,3),
                    "total_ms":round((finished-started)*1000,3),
                    "ok":self.calls[-1]["ok"]})
            return response

    def _get(self,provider,path="",params=None,**kw):
        from urllib.parse import urlsplit
        url=urlsplit(provider.base_url)
        if (self.local_only or len(self.calls)>=min(MAX_HTTP_CALLS,self.stage_limit) or url.scheme!="https"
                or url.hostname not in HOSTS or url.username or url.password or url.port not in (None,443)):
            return {"ok":False,"provider":provider.name,"failure_class":"QA_SCOPE_HOLD","attempts":0}
        # A single approved media-reference query per run, no asset download,
        # no pagination or original Wikimedia requests through another host.
        if url.hostname=="api.openverse.org":
            if (provider.name!="openverse" or path!="/v1/images/"
                    or not isinstance(params,dict)
                    or params.get("excluded_source")!="wikimedia"
                    or params.get("license_type")!="commercial"
                    or params.get("mature")!="false" or params.get("page_size")!=5
                    or not isinstance(params.get("q"),str) or not 0<len(params["q"])<=200
                    or set(params)!={"q","page_size","excluded_source","license_type","mature"}
                    or any(r.get("provider")=="openverse" for r in self.calls)):
                return {"ok":False,"provider":provider.name,"failure_class":"QA_SCOPE_HOLD","attempts":0}
        if url.hostname=="api.crossref.org":
            from qa.scholarly_metadata_probe import parameters,QUERIES
            allowed=[parameters(r[2]) for r in QUERIES]
            if (provider.name!="crossref_scholarly_metadata" or path!="/works"
                    or params not in allowed
                    or any(r.get("provider")=="crossref_scholarly_metadata" for r in self.calls)):
                return {"ok":False,"provider":provider.name,"failure_class":"QA_SCOPE_HOLD","attempts":0}
        # A refusal applies to the provider family, not every independent
        # service. Never switch to another Wikimedia host to evade a hold.
        family=("WIKIMEDIA" if url.hostname in {"vi.wikipedia.org","www.wikidata.org",
                    "commons.wikimedia.org","vi.wikivoyage.org"} else
                "OPEN_METEO" if url.hostname in {"api.open-meteo.com","geocoding-api.open-meteo.com"}
                else url.hostname)
        if family in self.blocked_families:
            self.deferred_calls+=1
            return {"ok":False,"provider":provider.name,"failure_class":"QA_SCOPE_HOLD","attempts":0}
        kw.update(max_attempts=1,follow_redirects=False)
        response=self.original(provider,path,params,**kw)
        raw=response.get("data")
        error=raw.get("error") if isinstance(raw,dict) else None
        api_error=response.get("provider_error_code") or (error.get("code") if isinstance(error,dict) else None)
        status=response.get("status_code")
        ok=response.get("ok") is True and status==200 and isinstance(raw,(dict,list)) and bool(raw) and not error and not (isinstance(raw,dict) and set(raw)=={"text"})
        self.calls.append({"provider":provider.name,"http_status":status,"ok":ok,
                           "failure_class":response.get("failure_class"),"api_error":api_error})
        if status in {403,429,503} or api_error in {"maxlag","ratelimited","readonly"}:
            self.stopped=True
            self.blocked_families.add(family)
        if response.get("ok") is True and not ok:
            # A provider error envelope or HTML is not a successful observation.
            return {**response,"ok":False,"data":None,"failure_class":"QA_INVALID_PROVIDER_PAYLOAD"}
        return response

def live_latency_summary(transport, stages):
    """Descriptive timings of this bounded QA run, never production SLO evidence."""
    samples=transport.latency_samples
    if len(samples)!=len(transport.calls):
        raise RuntimeError("Live latency sample count mismatch")
    def stats(rows,key):
        values=sorted(r[key] for r in rows)
        return {"n":len(values),"p50_ms":values[math.ceil(len(values)*0.5)-1] if values else None,
                "p95_ms":values[math.ceil(len(values)*0.95)-1] if values else None,
                "max_ms":values[-1] if values else None}
    def group(rows):
        return {k:stats(rows,k) for k in ("lock_wait_ms","transport_ms","total_ms")}
    return {"mode":"BOUNDED_INTERNET_QA_NOT_PRODUCTION","sample_count":len(samples),
            "successful_samples":sum(r["ok"] for r in samples),"all_attempts":group(samples),
            "by_provider":{name:group([r for r in samples if r["provider"]==name])
                           for name in sorted({r["provider"] for r in samples})},
            "stage_elapsed_ms":stages,"samples":samples,"production_performance":"NOT_MEASURED",
            "additional_http_calls":0,"formal_acceptance":False,"publication_authorized":False}


def retained_handoff(root, task, expected_receipt, next_tasks):
    """Reopen the shared store before handing results to the answer consumer."""
    from memory_brain import MemoryBrain
    memory = MemoryBrain(root, runtime_root=root)
    state = memory.refresh()
    receipt = None
    if expected_receipt is not None:
        receipt = (memory.get_shared_reference_review(task,expected_receipt["revision"])
                   if memory._shared is not None else
                   state.get("reference_review_receipts", {}).get(task["task_id"]))
        if (not isinstance(receipt, dict) or receipt != expected_receipt
                or any(receipt.get(key) != task.get(key) for key in ("task_id", "entity_id", "domain", "question"))
                or receipt.get("reference_only") is not True
                or receipt.get("claim_verified") is not False
                or receipt.get("publication_authorized") is not False):
            raise ValueError("Retained research receipt mismatch")
    keys = ("task_id", "entity_id", "domain", "question", "question_id", "parent_task_id", "parent_question_id", "reason")
    retained = set()
    for child in next_tasks:
        child_id = child["task_id"]
        saved = state["tasks"].get(child_id)
        if not isinstance(saved, dict) or any(saved.get(k) != child.get(k) for k in keys):
            raise ValueError("Retained follow-up task mismatch")
        retained.add(child_id)
    return receipt, len(retained)

def run_case(case,orch,engine,transport):
    start=len(transport.calls)
    entity=case["subject"];domain=case["domain"]
    entry={"case_id":case["case_id"],"role":case["role"],"domain":domain,
           "status":"HOLD_NO_LIVE_SOURCE","live":False,"contract_pass":None,
           "publication_authorized":False}
    try:
        with provider_budget(16):
            identity="adm:"+str(case["province_code"]) if case["scope"]=="PROVINCE" else None
            profile={"entity":entity,"name":entity,"entity_id":identity,"question":case["question"]}
            route=orch.plan_user_query(case["question"],[profile])
            task,=orch.research.plan([{**profile,"domain":domain,"publication_policy":"REVIEW_REQUIRED",
                                      "curator_approved_for_publication":False}],max_tasks=1)
            selection=reference_selection(task,case,transport,orch.collector.connector_manager.can_collect)
            entry["source_selection"]=selection
            selected_sources=selection["selected_sources"]
            task.update(review_lane=True,review_source_allowlist=selected_sources,
                        qa_diverse_reference_selection=True)
            if selection["media_lane"]:
                task.update(catalog_reference_review=True,independent_media_reference_only=True)
            if selection["article_lane"]:
                task["integrated_review_case"]=case
            orch.memory.remember_task(task)
            run=orch.execute_research_cycle({"research":{"tasks":[task]}},max_tasks=1,
                                           source_limit=SOURCE_CAP,generate_followups=True,followup_task_limit=6)
            if run["promoted_claims"] or run["knowledge_sync_events"]:
                raise RuntimeError("Unexpected publication")
            record=(run.get("collected") or [{}])[0].get("internet_pipeline") or {}
            # Inline duplicate research disabled: the actual research cycle just ran.
            # Direct live data calls in the real answer path remain available.
            receipt, retained_children = retained_handoff(orch.runtime_root, task, record.get("reference_receipt"), run.get("next_tasks", []))
            answer=engine.answer_with_research_review(case["question"],receipt)
            from self_qa_loop import evaluate_case
            contract=evaluate_case(case["question"],domain,answer)
            receipts=transport.calls[start:]
            live=any(r["ok"] for r in receipts)
            entry.update(status="LIVE_REVIEW_REQUIRED" if live else "HOLD_NO_LIVE_SOURCE",
                live=live,contract_pass=bool(contract["ok"]) if live else None,
                answer_status=answer.get("data_status"),answer=answer.get("answer"),
                task_id=task["task_id"],route_stage=route.get("stage"),
                selected_sources=selected_sources,planned_source_count=len(task["sources"]),
                reference_review=record.get("reference_review"),
                reference_receipt=receipt,
                retained_reference_read=receipt is not None,
                retained_followup_tasks=retained_children,
                reference_consumed=bool(answer.get("research_references")),
                pipeline_state=record.get("state"),
                source_reference_count=(record.get("source_discovery") or {}).get("count",0),
                alternative_reference_plan=selection["official_and_independent_reference_plan"],
                independent_source_execution="REVIEW_REQUIRED" if not selected_sources else "EXISTING_APPROVED_CONNECTOR",
                official_authority_review={k:v for k,v in
                    (record.get("official_authority_review") or {}).items() if k!="receipts"},
                evidence_state=(record.get("evidence") or {}).get("status"),
                promotion=record.get("promotion",{}).get("reason"),
                sync_processed=(record.get("sync") or {}).get("processed",0),
                remembered_claims=run.get("remembered_claims",0),
                evidence_records=run.get("evidence_records_written",0),
                followup_tasks=run.get("next_research_tasks",0),
                official_source_hold=domain in {"CURRENT","EVENT","FESTIVAL","SAFETY","SERVICE"},
                failures=contract.get("failures",[]),
                answer_evidence_audit=answer_evidence_diagnostics(case,answer),
                pending_quality_review=orch.completion_ledger.pending_quality_review(task))
    except Exception as exc:
        entry.update(status="ERROR",live=False,contract_pass=None,error_type=type(exc).__name__)
    entry["http_receipts"]=transport.calls[start:]
    return entry

def disposable_qa_dsn(env):
    # The workflow provides the dynamically assigned local service port.
    # Reconstruct the entire connection string from a validated numeric port;
    # an arbitrary DSN, remote host or production role is never accepted.
    port=env.get("HDVIA_INTEGRATED_QA_SERVICE_PORT","")
    if not isinstance(port,str) or not port.isascii() or not port.isdecimal() or not 1024<=int(port)<=65535 or str(int(port))!=port:
        raise RuntimeError("Invalid disposable QA service port")
    dsn=f"host=127.0.0.1 port={port} dbname=hdvia_integrated_qa user=hdvia_test password=hdvia_ci_fixture_only"
    if env.get("HDVIA_QA_KNOWLEDGE_DATABASE_URL")!=dsn:
        raise RuntimeError("Disposable QA service DSN mismatch")
    return dsn

def append_reviewed_increment(ledger,bus,sync,reviewed):
    """Replay the exact reviewed increment, not a grant for new discoveries.

    The caller loads the committed review packet, checks it against the draft
    seed and enforces disposable QA isolation. Every write uses the existing
    revision CAS. Re-emitting an already committed revision repairs a crash
    between append and event; a changed or revoked claim is never restored.
    """
    from knowledge_claims import has_public_evidence
    if not reviewed or len(reviewed)>100 or len({r["knowledge_id"] for r in reviewed})!=len(reviewed):
        raise ValueError("Invalid reviewed increment inventory")
    if not all(has_public_evidence(r) and r.get("revision")==1 and
               r.get("publication_status")=="APPROVED_FOR_PUBLICATION" for r in reviewed):
        raise ValueError("Unreviewed increment")
    # Check every current row before writes. A concurrent writer is also
    # checked by the per-row CAS and the committed payload readback.
    for row in reviewed:
        current=ledger.current(row["knowledge_id"])
        if current is not None and current!=row:
            raise ValueError("Reviewed increment conflicts with current revision")
    written=0
    for row in reviewed:
        kid=row["knowledge_id"]
        if ledger.current(kid) is None:
            outcome=ledger.append(row,expected_revision=0)
            written+=int(outcome=="COMMITTED")
        if ledger.current(kid)!=row:
            raise ValueError("Reviewed increment write not confirmed")
        bus.publish("KNOWLEDGE_VERIFIED",row)
        bus.publish("KNOWLEDGE_UPDATED",{
            **{key:row.get(key) for key in ("knowledge_id","entity","domain","entity_id",
                                          "topic_id","related_entity_id","revision","publication_status")},
            "propagation":["KNOWLEDGE_GRAPH","RAG","JOURNEY","MEDIA","CONVERSATION"]})
    result=sync.sync()
    if result.get("ok") is not True:
        raise ValueError("Reviewed increment sync failed")
    return {"written":written,"dispatches_processed":result["processed"]}


def initialize_shared_qa():
    """Disposable GitHub service only; import reviewed baseline, never production."""
    if (os.environ.get("HDVIA_INTEGRATED_SHARED_QA")!="1"
            or os.environ.get("GITHUB_ACTIONS")!="true"
            or os.environ.get("GITHUB_REPOSITORY")!="thanhhaitk01/hdvia"
            or os.environ.get("GITHUB_EVENT_NAME")!="pull_request"
            or os.environ.get("GITHUB_HEAD_REF")!="qa/issue-59-release-gate"
            or os.environ.get("VERCEL_ENV")!="qa"
            or os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND")!="postgres"
            or os.environ.get("HDVIA_KNOWLEDGE_LEDGER_BACKEND")!="postgres"):
        raise RuntimeError("Explicit disposable shared QA configuration required")
    qa_dsn=disposable_qa_dsn(os.environ)
    from psycopg import connect
    from knowledge_claims import latest_claims,claim_revision,validate_ledger_record,read_packaged_ledger,has_public_evidence
    from knowledge_ledger import configured_postgres
    base=Path(__file__).resolve().parents[1]
    warehouse=base/"data/warehouse"
    seed=json.loads((warehouse/"typed_knowledge_seed_v3.json").read_text(encoding="utf8"))["records"]
    archived=read_packaged_ledger(str(warehouse/"validated_knowledge.jsonl"))
    if not archived:
        raise RuntimeError("Missing reviewed baseline ledger")
    latest=latest_claims([*seed,*archived])
    rows=[{**row,"knowledge_id":validate_ledger_record(row),"revision":claim_revision(row)}
          for row in latest.values()]
    with connect(qa_dsn) as conn:
        for migration in ("001_knowledge_ledger.sql","002_knowledge_ledger_runtime.sql",
                          "003_knowledge_ledger_task_checkpoint.sql"):
            conn.execute((base/"migrations"/migration).read_text(encoding="utf8"))
    ledger=configured_postgres()
    from reviewed_heritage_claims import compile_reviewed_depth_claims
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import KnowledgeSyncEngine
    from task_checkpoint_store import configured_task_checkpoints
    # Begin from the earlier snapshot. Apply the new, explicitly reviewed
    # increment via normal append/event/sync, not bulk baseline import.
    reviewed=compile_reviewed_depth_claims()
    ids={r["knowledge_id"] for r in reviewed}
    expected={r["knowledge_id"]:r for r in rows}
    if len(ids)!=24 or any(expected.get(r["knowledge_id"])!=r for r in reviewed):
        raise RuntimeError("Reviewed increment differs from release seed")
    baseline=[r for r in rows if r["knowledge_id"] not in ids]
    ledger.initialize(baseline)
    from knowledge_release_alignment import compare_inventory
    before=compare_inventory(rows,[json.loads(r) for r in ledger.snapshot()])
    if before["states"].get("MISSING_REVIEWED_REVISION")!=len(ids) or before["exact_expected"]!=len(baseline):
        raise RuntimeError("Unexpected release baseline alignment")
    runtime=Path(os.environ["HDVIA_RUNTIME_ROOT"])
    first=append_reviewed_increment(ledger,KnowledgeEventBus(runtime),
                                   KnowledgeSyncEngine(runtime),reviewed)
    # A new producer/consumer object re-opens the durable shared store.
    replay=append_reviewed_increment(ledger,KnowledgeEventBus(runtime),
                                    KnowledgeSyncEngine(runtime),reviewed)
    if first["written"]!=len(ids) or first["dispatches_processed"]!=2*len(ids) or replay!={"written":0,"dispatches_processed":0}:
        raise RuntimeError("Reviewed increment/replay contract failed")
    store=configured_task_checkpoints()
    for row in reviewed:
        event_id=KnowledgeEventBus.identity("KNOWLEDGE_VERIFIED",row)
        receipt=store.current("knowledge-dispatch:"+event_id)
        if not receipt or receipt["payload"].get("status")!="READY_FOR_DOWNSTREAM_CONSUMPTION" or receipt["payload"].get("knowledge_id")!=row["knowledge_id"]:
            raise RuntimeError("Missing exact dispatch receipt")
    retained=[json.loads(row) for row in ledger.snapshot()]
    after=compare_inventory(rows,retained)
    if not after["all_expected_exact"] or after["extra_current_records_preserved"]:
        raise RuntimeError("Shared QA baseline mismatch")
    # Keep summary in the integrated report; no new claims or release grants.
    def summary(report):
        return {k:v for k,v in report.items() if k!="details"}
    return {"mode":"DISPOSABLE_POSTGRESQL_QA","baseline_records":len(baseline),
            "release_alignment_before":summary(before),"release_alignment_after":summary(after),
            "baseline_public_records":sum(has_public_evidence(r) for r in baseline),
            "final_public_records":sum(has_public_evidence(r) for r in rows),
            "reviewed_increment":first,"idempotent_replay":replay,
            "increment_new_live_verifications":0,
            "production_writes":0,"publication_authorized":False}

@contextmanager
def running_application(root, target):
    """Boot the real application on an isolated loopback listener.

    The listener exists only during this QA run. Public health requests use
    actual HTTP; research probes below reuse the application's engine objects.
    No privileged login, production datastore, or persistent deployment.
    """
    import http.client
    import subprocess
    import time
    from werkzeug.serving import make_server
    if subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() != target:
        raise RuntimeError("QA checkout does not match the requested commit")
    for key in ("VERCEL", "NEON_DATABASE_URL", "NEON_POSTGRES_URL",
                "NEON_DATABASE_URL_UNPOOLED", "DATABASE_URL", "POSTGRES_URL",
                "POSTGRES_PRISMA_URL", "SUPABASE_DB_URL", "HDVIA_PREVIEW_DATABASE_URL","HDVIA_RUNTIME_DATABASE_URL",
                "HDVIA_ADMIN_EMAIL",
                "HDVIA_DEMO_ADMIN_PASSWORD", "OPENAI_API_KEY", "GEMINI_API_KEY",
                "ANTHROPIC_API_KEY", "HDVIA_OPENAI_COMPAT_API_KEY", "OPENROUTER_API_KEY",
                "GROQ_API_KEY", "CLOUDFLARE_AI_TOKEN"):
        if os.environ.get(key):
            raise RuntimeError("Unexpected non-isolated configuration: " + key)
    shared=os.environ.get("HDVIA_INTEGRATED_SHARED_QA")=="1"
    if shared:
        shared_baseline=initialize_shared_qa()
    elif os.environ.get("HDVIA_QA_KNOWLEDGE_DATABASE_URL") or os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND","file")!="file":
        raise RuntimeError("Unexpected shared datastore configuration")
    else:
        shared_baseline=None
    if not os.environ.get("HDVIA_SECRET_KEY"):
        raise RuntimeError("Explicit QA-only secret required")
    started = time.monotonic()
    import app as hd
    if (Path(hd.RUNTIME_DIR).resolve() != Path(root).resolve()
            or Path(hd.hdvia21_orchestrator.runtime_root).resolve() != Path(root).resolve()
            or hd.database_url()):
        raise RuntimeError("Runtime isolation mismatch")
    listener = make_server("127.0.0.1", 0, hd.app, threaded=False)
    worker = threading.Thread(target=listener.serve_forever, daemon=True)
    worker.start()
    try:
        statuses = {}
        for path in ("/health", "/__version"):
            connection = http.client.HTTPConnection("127.0.0.1", listener.server_port, timeout=30)
            try:
                connection.request("GET", path)
                response = connection.getresponse()
                status = response.status
                data = json.loads(response.read(1024 * 1024))
                statuses[path] = status
                if status != 200 or data.get("service") != "HDVIA":
                    raise RuntimeError("Application readiness HTTP failure")
                if path == "/health" and data.get("status") != "ok":
                    raise RuntimeError("Application health not ready")
                if path == "/__version" and data.get("commit") != target:
                    raise RuntimeError("Application identity mismatch")
            finally:
                connection.close()
        if not Path(hd.DB).is_file() or not hd._runtime_initialized:
            raise RuntimeError("Application database not initialized")
        from hdvia_automation_coordinator import inventory
        from hdvia_evolution_control import extension_inventory
        capabilities = inventory(Path(hd.BASE)) + extension_inventory()
        evidence = {"mode": "ISOLATED_REAL_APP_LOOPBACK_QA",
                    "target_sha": target, "http_statuses": statuses,
                    "startup_seconds": round(time.monotonic() - started, 3),
                    "database": "ISOLATED_SQLITE", "research_storage": shared_baseline or {"mode":"ISOLATED_FILE_QA"},
                    "app_owned_engines": True,
                    "capability_inventory": len(capabilities),
                    "capabilities_missing_files": [r["id"] for r in capabilities if r.get("missing_files")],
                    "capability_acceptance": "NOT_VERIFIED",
                    "probe_scope": "PUBLIC_HEALTH_HTTP_AND_APP_OWNED_ENGINE_PROBES",
                    "public_endpoint": False, "persistent_service": False,
                    "authenticated_http_tested": False, "production_writes": 0}
        yield hd, evidence
    finally:
        listener.shutdown()
        listener.server_close()
        worker.join(timeout=5)


def run_journey_trial(orch,engine,transport,*,journey_engine=None):
    """Use the actual core itinerary, live weather, route and risk engines.
    The public synthetic itinerary contains known catalog points only.
    No user trip, private data, image model, or publication is involved.
    """
    from datetime import datetime,timezone,timedelta
    from journey_engine.engine import JourneyIntelligenceEngine
    from api_adapters import OPEN_API_ADAPTER
    from journey_intelligence_2_4 import JourneyIntelligence24
    raw="Ngày 1: Đà Nẵng - Hội An"
    day=datetime.now(timezone(timedelta(hours=7))).date().isoformat()
    start=len(transport.calls)
    try:
        with provider_budget(24), patch.object(OPEN_API_ADAPTER,"live_routing",True), \
             patch.object(JourneyIntelligenceEngine,"_nominatim",return_value=None):
            # The legacy direct urllib fallback bypasses the shared transport
            # cap. Hold that path in this QA lane; known catalog points and
            # the real shared public geocoder remain available.
            result=(journey_engine if journey_engine is not None else JourneyIntelligenceEngine()).analyze("Kiểm thử Hành Trình AI",raw,start_date=day)
            points=result.get("places") or []
            plan=orch.plan_user_query(raw,[{"entity":p["name"],"question":raw} for p in points])
            risk=result.get("risk_map") or {}
            rank=JourneyIntelligence24().plan("Đà Nẵng","Hội An",len(result.get("days") or []),
                [{"name":p["name"],"route_fit":1.0 if p.get("lat") is not None and p.get("lon") is not None else 0.0,
                  "weather_score":0.4 if (risk.get(p["name"]) or {}).get("level") in {"HIGH","MEDIUM"} else 0.0}
                 for p in points],weather=result.get("weather"),status={"weather_provider_status":result.get("weather_provider_status")})
            answer=engine.answer("Còn thời tiết trong hành trình thì sao?",journey=result,allow_inline_research=False)
        receipts=transport.calls[start:]
        live_weather=any(r["provider"]=="open_meteo" and r["ok"] for r in receipts)
        live_route=any(r["provider"]=="osrm" and r["ok"] for r in receipts)
        return {"status":"LIVE_REVIEW_REQUIRED" if live_weather and live_route else "HOLD_INCOMPLETE_LIVE_DATA",
                "weather_http_ok":live_weather,"route_http_ok":live_route,
                "days":len(result.get("days") or []),"places":[p["name"] for p in points],
                "weather_provider_status":result.get("weather_provider_status"),
                "route_provider_status":result.get("route_provider_status"),
                "risk_locations":len(risk),"plan_b_days":len(result.get("plan_b") or []),
                "briefing_days":len(result.get("briefing") or []),
                "orchestration":plan.get("stage"),"ranked_stops":rank.get("candidate_count"),
                "followup_answer_status":answer.get("data_status"),
                "human_review":"REQUIRED","official_safety_clearance":False,
                "http_receipts":receipts,"publication_authorized":False}
    except Exception as exc:
        return {"status":"ERROR","error_type":type(exc).__name__,
                "http_receipts":transport.calls[start:],"publication_authorized":False}

def retest_live_route_gaps(engine,transport,report,run_number):
    """Exercise actual failed route questions under the existing HTTP cap.

    This is a separate diagnostic; never replace the original Self-QA score.
    Do not declare an unavailable alternative or a road safe just to pass.
    """
    from api_adapters import OPEN_API_ADAPTER
    from self_qa_loop import evaluate_case
    gaps=[r for r in report.get("failures",[]) if r.get("expected_domain")=="ROUTE"
          and isinstance(r.get("query"),str)]
    if not gaps:
        return {"selected":0,"retested":0,"results":[],"external_calls":0,
                "formal_score_delta":0,"publication_authorized":False}
    # Advance one slot rather than four: with a three-call stage cap a
    # four-slot stride permanently starves some cases in an eight-case bank.
    offset=(run_number-1)%len(gaps)
    selected=(gaps[offset:]+gaps[:offset])[:4]
    start=len(transport.calls)
    results=[]
    with patch.object(OPEN_API_ADAPTER,"live_routing",True):
        for case in selected:
            if len(transport.calls)>=min(MAX_HTTP_CALLS,transport.stage_limit) or "router.project-osrm.org" in transport.blocked_families:
                break
            before=len(transport.calls)
            with provider_budget(8):
                answer=engine.answer(case["query"],allow_inline_research=False)
            grade=evaluate_case(case["query"],"ROUTE",answer)
            receipts=transport.calls[before:]
            diagnostics=answer.get("route_diagnostics") or {}
            from selfqa_research_queue import digest as report_digest
            subject=case.get("entity_name")
            case_id=report_digest(json.dumps([subject,"ROUTE",case["query"]],
                                            ensure_ascii=False).encode())
            results.append({"case_id":case_id,"subject":subject,
                            "question":case["query"],"answer":answer.get("answer"),
                            "contract_pass":bool(grade["ok"]),"failures":grade["failures"],
                            "provider_live":any(r["provider"]=="osrm" and r["ok"] for r in receipts),
                            "state":diagnostics.get("state"),"route_option_count":len(answer.get("route_alternatives") or []),
                            "traffic_verified":diagnostics.get("traffic_verified") is True,
                            "weather_safety_verified":diagnostics.get("weather_safety_verified") is True,
                            "http_receipts":receipts,"publication_authorized":False})
    return {"selected":len(selected),"retested":len(results),"total_route_gaps":len(gaps),
            "contract_pass":sum(r["contract_pass"] and r["provider_live"] for r in results),
            "external_calls":len(transport.calls)-start,"results":results,
            "formal_score_delta":0,"publication_authorized":False}


def reviewed_national_delivery(engine,transport):
    """Re-use the app's actual reader after importing its isolated ledger.

    This verifies scoped delivery, not source independence, completeness or
    a live-source success. Full answer gaps remain visible; no promotion.
    """
    from reviewed_heritage_claims import compile_reviewed_claims
    from self_qa_loop import evaluate_case
    claims=compile_reviewed_claims()
    rows=[]
    before=len(transport.calls)
    prior_mode=transport.local_only
    transport.local_only=True
    try:
        for row in claims:
            name,eid,kid=row["entity"],row["entity_id"],row["knowledge_id"]
            query="Văn hóa "+name
            result=engine.answer(query,allow_inline_research=False)
            evidence=result.get("knowledge_evidence") or []
            matched=[r for r in evidence if isinstance(r,dict)
                     and r.get("entity_id")==eid and r.get("claim_key")=="topic:18"
                     and r.get("status")=="VERIFIED" and kid in r.get("claim_ids",[])
                     and row["sources"][0] in r.get("source_urls",[])]
            grade=evaluate_case(query,"CULTURE",result)
            # Also inspect the additional dimensions instead of mistaking
            # a designation example for a complete cultural explanation.
            richer=engine.answer("Giá trị văn hóa, tín ngưỡng, phong tục và nghề truyền thống tại "+name+" là gì?",
                                 allow_inline_research=False)
            coverage=(richer.get("cognition") or {}).get("coverage",[])
            missing=sorted({r["topic_id"] for r in coverage if isinstance(r,dict)
                           and r.get("entity_id")==eid and isinstance(r.get("topic_id"),str)
                           and r.get("status")!="AVAILABLE"})
            rows.append({"entity_id":eid,"claim_id":kid,"claim_delivered":bool(matched),
                         "contract_pass":grade["ok"],"status":result.get("data_status"),
                         "missing_requested_topics":missing,
                         "multi_topic_complete":(richer.get("cognition") or {}).get("complete") is True,
                         "publication_authorized":False})
        from reviewed_heritage_claims import compile_reviewed_depth_claims
        from knowledge_cognition import BY_ID
        depth=[]
        for row in compile_reviewed_depth_claims():
            eid,topic,kid=row["entity_id"],row["topic_id"],row["knowledge_id"]
            query=BY_ID[topic][2][0]+" "+row["entity"]
            result=engine.answer(query,allow_inline_research=False)
            matched=any(isinstance(e,dict) and e.get("entity_id")==eid
                        and e.get("claim_key")==topic and e.get("status")=="VERIFIED"
                        and {"knowledge_id":kid,"revision":row["revision"]} in e.get("claim_revisions",[])
                        and set(row["sources"]).intersection(e.get("source_urls",[]))
                        for e in result.get("knowledge_evidence",[]))
            # Exact delivery alone is not a quality pass. Keep the actual
            # response contract and unresolved scope next to the revision.
            from qa.heritage_answer_regression import depth_expected_domain
            expected_domain=depth_expected_domain(topic)
            grade=evaluate_case(query,expected_domain,result)
            from cognitive_evidence_bridge import typed_review
            review=typed_review(result)
            depth.append({"entity_id":eid,"topic_id":topic,"claim_id":kid,
                          "revision":row["revision"],"question":query,
                          "expected_domain":expected_domain,"actual_intent":result.get("intent"),
                          "delivered_exact_revision":matched,"status":result.get("data_status"),
                          "contract_pass":bool(grade["ok"]),
                          "failures":grade["failures"],"scope_review":review["status"],
                          "actual_answer":result.get("answer"),
                          "quality_state":("TRACEABLE_CONTRACT_PASS_REVIEW_REQUIRED"
                              if matched and grade["ok"] and review["status"]=="TRACEABLE_SCOPE"
                              else "ANSWER_QUALITY_GAP_REMAINS"),
                          "quality_gap_closed":False,"publication_authorized":False})
    finally:
        transport.local_only=prior_mode
    if len(transport.calls)!=before:
        raise RuntimeError("Unexpected network call in retained delivery")
    # Require actual reader delivery in the explicitly shared QA path.
    # No fallback to the packaged file and no manufactured completeness.
    if os.environ.get("HDVIA_INTEGRATED_SHARED_QA")=="1" and (not all(r["claim_delivered"] for r in rows) or not all(r["delivered_exact_revision"] for r in depth)):
        print("HDVIA_SHARED_DELIVERY_FAILURE "+json.dumps({"rows":rows,"increment_rows":depth},ensure_ascii=False))
        raise RuntimeError("Reviewed provincial claims not delivered by shared reader")
    # Retain the exact remaining facets as a review handoff rather than
    # merely reporting an aggregate missing-topic count. These are not grants
    # to fetch or publish, nor assertions that all topics apply everywhere.
    from research_brain import ResearchBrain
    from knowledge_cognition import BY_ID
    from qa.heritage_answer_regression import depth_expected_domain
    from collections import defaultdict
    names={row["entity_id"]:row["entity"] for row in claims}
    requests=[]
    for item in rows:
        for topic in item["missing_requested_topics"]:
            if topic not in {"topic:18/customs","topic:20","topic:25"}:
                continue
            eid=item["entity_id"]
            requests.append({"question_id":f"national-depth-review:{eid}:{topic}",
                "entity_id":eid,"entity":names[eid],"topic_id":topic,
                "domain":("CULTURE" if topic=="topic:25" else depth_expected_domain(topic)),
                "question":BY_ID[topic][2][0]+" "+names[eid],
                "review_only":True,"execution_authorized":False,"source_read_authorized":False,
                "curator_approved_for_publication":False,"publication_policy":"REVIEW_REQUIRED",
                "required_claim_scopes":[{"entity_id":eid,"topic_id":topic}]})
    planned=ResearchBrain().plan(requests,max_tasks=max(1,len(requests)))
    if len(planned)!=len(requests) or len({t["task_id"] for t in planned})!=len(requests):
        raise RuntimeError("Incomplete depth research handoff")
    handoff=[{"task_id":t["task_id"],"question_id":t["question_id"],
              "entity_id":t["entity_id"],"topic_id":t["topic_id"],"question":t["question"],
              "domain":t["domain"],"required_claim_scopes":t["required_claim_scopes"],
              "alternative_reference_plan":t.get("alternative_reference_plan"),
              "official_authority_review":t.get("official_authority_review"),
              "review_only":True,"source_read_authorized":False,"execution_authorized":False,
              "publication_authorized":False,"state":"WAIT_AUTHORIZED_EXACT_EVIDENCE"}
             for t in planned]
    return {"provinces":len(rows),"exact_claims_delivered":sum(r["claim_delivered"] for r in rows),
            "depth_research_handoff_count":len(handoff),
            "depth_research_handoff":handoff,
            "contract_pass":sum(r["contract_pass"] for r in rows),
            "complete_multi_topic_answers":sum(r["multi_topic_complete"] for r in rows),
            "increment_claims_tested":len(depth),
            "increment_exact_revisions_delivered":sum(r["delivered_exact_revision"] for r in depth),
            "increment_rows":depth,
            "increment_traceable_contract_pass":sum(r["quality_state"]=="TRACEABLE_CONTRACT_PASS_REVIEW_REQUIRED" for r in depth),
            "increment_answer_gaps":sum(r["quality_state"]=="ANSWER_QUALITY_GAP_REMAINS" for r in depth),
            "missing_topics":dict(Counter(t for r in rows for t in r["missing_requested_topics"])),
            "external_calls":0,"verified_new_claims":0,"production_writes":0,
            "publication_authorized":False,"rows":rows}


def seal_integrated_report(report):
    """Bind actual integrated QA evidence to its checkout; no release authority."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    from knowledge_integrity import record_bytes, content_digest, merkle_root, inclusion_proof, verify_inclusion
    from release_integrity_signature import manifest, sign_manifest, verify_manifest
    if "integrity_receipt" in report:
        raise ValueError("Report already sealed")
    target=report["target_sha"]
    sections=("cases","journey_trial","runtime_readiness","national_reviewed_claim_delivery")
    if "topical_review_bridge" in report:
        sections+=("topical_review_bridge",)
    if "scholarly_metadata_probe" in report:
        sections+=("scholarly_metadata_probe",)
    if "adaptive_selfqa" in report:
        sections+=("adaptive_selfqa",)
    if "manual_provenance_recheck" in report:
        sections+=("manual_provenance_recheck",)
    if "completed_research_answer_review" in report:
        sections+=("completed_research_answer_review",)
    if "live_latency" in report:
        sections+=("live_latency",)
    rows=[{"section":name,"value":report[name]} for name in sections]
    root=merkle_root(rows)
    for index,row in enumerate(rows):
        proof=inclusion_proof(rows,index)
        if not verify_inclusion(row,index=index,count=len(rows),proof=proof,trusted_root=root):
            raise RuntimeError("Integrated report Merkle self-check failed")
        if verify_inclusion({**row,"modified":True},index=index,count=len(rows),proof=proof,trusted_root=root):
            raise RuntimeError("Modified integrated evidence accepted")
    binding={"target_sha":target,"run_id":report["run_id"],
             "report_sha256":content_digest(record_bytes(report)),
             "merkle_root":root,"sections":list(sections),
             "formal_acceptance":False,"publication_authorized":False}
    raw=record_bytes(binding)
    artifacts={"integrated-evidence-binding.json":raw}
    value=manifest(target,artifacts)
    key=Ed25519PrivateKey.generate()
    signature=sign_manifest(value,key)
    public=key.public_key()
    if not verify_manifest(value,signature,public,checkout=target,artifacts=artifacts):
        raise RuntimeError("Integrated report signature self-check failed")
    if verify_manifest(value,signature,public,checkout=target,artifacts={"integrated-evidence-binding.json":raw+b" "}):
        raise RuntimeError("Modified report binding accepted")
    return {"binding":binding,"manifest":value,"signature":signature,
            "public_key_hex":public.public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex(),
            "key_trust":"DISPOSABLE_CI_SELF_TEST_NOT_TRUST_ANCHOR",
            "section_checks":len(rows),"modified_evidence_rejected":True,
            "signature_verified_in_process":True,"external_calls":0,
            "release_authorized":False,"publication_authorized":False}


def main():
    if (os.environ.get("HDVIA_INTEGRATED_LIVE_QA")!="1"
            or os.environ.get("GITHUB_ACTIONS")!="true"
            or os.environ.get("GITHUB_RUN_ATTEMPT")!="1"
            or os.environ.get("GITHUB_REPOSITORY")!="thanhhaitk01/hdvia"
            or os.environ.get("HDVIA_KNOWLEDGE_LEDGER_BACKEND") not in {"file","postgres"}):
        raise RuntimeError("Explicit guarded first-attempt QA required")
    if ((os.environ.get("HDVIA_KNOWLEDGE_LEDGER_BACKEND")=="postgres")
            != (os.environ.get("HDVIA_INTEGRATED_SHARED_QA")=="1")):
        raise RuntimeError("Shared QA backend mismatch")
    target=os.environ["SELFQA_TARGET_SHA"]
    if not re.fullmatch(r"[0-9a-f]{40}",target):raise ValueError("Invalid target")
    number=int(os.environ["GITHUB_RUN_NUMBER"]);rid=int(os.environ["GITHUB_RUN_ID"])
    rows=pool();entries,legacy,retest=prior(rows,number)
    from public_apis import PublicProvider
    transport=LiveTransport(PublicProvider.get)
    cases=[];selected=quality_batch(rows,entries,number,migration_retest=retest)
    stage_times={}
    with tempfile.TemporaryDirectory(prefix="hdvia-integrated-review-") as root:
        with patch.dict(os.environ,{"HDVIA_RUNTIME_ROOT":root,"VERCEL_GIT_COMMIT_SHA":target}), patch.object(PublicProvider,"get",new=lambda self,*a,**kw:transport.get(self,*a,**kw)), running_application(root,target) as (hd, runtime_readiness):
            orch=hd.hdvia21_orchestrator
            engine=hd.conversation_engine
            national_delivery=reviewed_national_delivery(engine,transport)
            from qa.manual_provenance_recheck import audit
            from reviewed_heritage_claims import compile_reviewed_depth_claims
            manual_provenance_recheck=audit(compile_reviewed_depth_claims())
            from qa.topical_review_bridge import plan_topical_review
            depth_path=Path("qa-results/selfqa-depth-review.json")
            depth_report=json.loads(depth_path.read_text(encoding="utf8"))
            prior_local=transport.local_only
            call_count=len(transport.calls)
            transport.local_only=True
            try:
                topical_review=plan_topical_review(depth_report,target=target,run_number=number,engine=engine)
                from qa.adaptive_selfqa import audit_baseline,run_challenges
                from province_data import PROVINCES_CURRENT
                baseline_doc=json.loads(Path("data/self_qa/latest_report.json").read_text(encoding="utf8"))
                actual_doc=json.loads(Path("qa-results/selfqa-actual-answers.json").read_text(encoding="utf8"))
                adaptive_selfqa={"baseline":audit_baseline(baseline_doc,actual_doc,target=target),
                                 "challenge":run_challenges(national_delivery,PROVINCES_CURRENT,number,engine)}
            finally:
                transport.local_only=prior_local
            if len(transport.calls)!=call_count:
                raise RuntimeError("Unexpected network request during topical retest")
            # Reserve one of the existing 13 requests for independent
            # bibliographic discovery; never increase the global allowance.
            from qa.scholarly_metadata_probe import run_probe
            with transport.stage_budget(1):
                scholarly_probe=run_probe(number)
            # Preserve opportunities for knowledge research after the dynamic
            # journey and route diagnostics. No additional HTTP allowance.
            started=time.perf_counter()
            with transport.stage_budget(4):
                journey_trial=run_journey_trial(orch,engine,transport,journey_engine=hd.engine)
            stage_times["journey_trial"]=round((time.perf_counter()-started)*1000,3)
            baseline_path=Path("data/self_qa/latest_report.json")
            baseline_raw=baseline_path.read_bytes() if baseline_path.is_file() else b""
            baseline=json.loads(baseline_raw) if baseline_raw else {}
            if baseline and baseline.get("target_sha")!=target:
                raise RuntimeError("Route retest report checkout mismatch")
            started=time.perf_counter()
            with transport.stage_budget(3):
                route_gap_retest=retest_live_route_gaps(engine,transport,baseline,number)
            stage_times["route_gap_retest"]=round((time.perf_counter()-started)*1000,3)
            for case in selected:
                if len(transport.calls)>=MAX_HTTP_CALLS:break
                blocked_before=transport.deferred_calls
                previous=entries.get(case["case_id"])
                started=time.perf_counter()
                row=run_case(case,orch,engine,transport)
                row["qa_elapsed_ms"]=round((time.perf_counter()-started)*1000,3)
                row["previous_contract_pass"]=previous.get("contract_pass") if previous else None
                row["retest"]=previous is not None
                cases.append(row)
                # If the family was already held, the case never got a
                # network opportunity. Do not consume its future turn.
                if not row["http_receipts"] and (transport.deferred_calls>blocked_before
                        or ("WIKIMEDIA" in transport.blocked_families
                            and row.get("independent_source_execution")=="REVIEW_REQUIRED")):
                    row["deferred_by_family_hold"]=True
                    continue
                # If a regression attempt never reached a live provider, keep
                # the prior coverage receipt. The new failed attempt is still
                # in cases and cannot be counted as an improvement.
                if previous and previous.get("live") is True and not row["live"]:
                    row["prior_live_receipt_retained"]=True
                    continue
                # Prior receipt retains coverage only, never replays arbitrary text or URLs.
                entries[case["case_id"]]={k:row[k] for k in ("status","live","contract_pass")}
                review=row.get("reference_review") or {}
                if row.get("reference_receipt"):
                    entries[case["case_id"]]["reference_receipt"]=row["reference_receipt"]
                if review.get("reference_tasks"):
                    entries[case["case_id"]]["reference_tasks"]=review["reference_tasks"]
            # Consume actual completion receipts, never a synthetic research
            # success. The positive-path unit test is separate from live totals.
            from qa.completed_research_answer_review import batch, retained_pending
            from knowledge_layer import load_typed_claims
            pending=retained_pending(orch.runtime_root,orch.completion_ledger,run_number=number)
            pending.update({r["pending_quality_review"]["completion_id"]:r["pending_quality_review"]
                            for r in cases if r.get("pending_quality_review")})
            def lookup(kid):
                return next((r for r in load_typed_claims() if r.get("knowledge_id")==kid),None)
            prior_local=transport.local_only
            call_count=len(transport.calls)
            transport.local_only=True
            try:
                completed_research_answer_review=batch(list(pending.values()),engine,lookup=lookup,run_number=number)
                # Exercise the real answer engine with known retained claims.
                # This is an explicitly separate control, not evidence of new
                # research completion or an authorization to publish.
                from qa.completed_research_answer_review import retained_controls
                from reviewed_heritage_claims import compile_reviewed_depth_claims
                completed_research_answer_review["retained_answer_controls"]=retained_controls(
                    compile_reviewed_depth_claims(),engine,lookup=lookup,run_number=number)
            finally:
                transport.local_only=prior_local
            if len(transport.calls)!=call_count:
                raise RuntimeError("Unexpected network request in completed research answer review")
    live=sum(r["live"] for r in entries.values())
    passed=sum(r["live"] and r["contract_pass"] is True for r in entries.values())
    report={"policy":POLICY,"target_sha":target,"run_number":number,"run_id":rid,
            "pool_sha256":digest(rows),"pool_size":len(rows),"selected":len(selected),
            "article_review_revision":2,"retested_this_run":sum(r["retest"] for r in cases),
            "structured_reads_this_run":sum(bool((r.get("reference_review") or {}).get("structured_reference")) for r in cases),
            "references_consumed_this_run":sum(bool(r.get("reference_consumed")) for r in cases),
            "retained_reference_reads_this_run":sum(bool(r.get("retained_reference_read")) for r in cases),
            "retained_followup_tasks_this_run":sum(r.get("retained_followup_tasks",0) for r in cases),
            "article_reads_this_run":sum(bool((r.get("reference_review") or {}).get("article_read")) for r in cases),
            "exact_review_tasks_this_run":sum(len((r.get("reference_review") or {}).get("reference_tasks",[])) for r in cases),
            "contract_improved_this_run":sum(r["retest"] and r["previous_contract_pass"] is not True and r["contract_pass"] is True for r in cases),
            "processed_this_run":len(cases),"live_evaluated_this_run":sum(r["live"] for r in cases),
            "live_evaluated_total":live,"live_contract_pass_total":passed,
            "not_yet_live_evaluated":len(rows)-live,"visited_total":len(entries),
            "held_or_error_total":len(entries)-live,"unvisited_total":len(rows)-len(entries),
            "legacy_reference_attempts":legacy,"http_calls":len(transport.calls),
            "successful_http_responses":sum(r["ok"] for r in transport.calls),
            "stopped_for_provider":transport.stopped,"blocked_provider_families":sorted(transport.blocked_families),
            "source_selection_summary":{
                "selected_families":dict(Counter(f for r in cases for f in
                    (r.get("source_selection") or {}).get("selected_families",[]))),
                "eligibility_states":dict(Counter((r.get("source_selection") or {}).get("live_source_diversity","UNAVAILABLE") for r in cases)),
                "hold_reasons":dict(Counter(h["reason"] for r in cases for h in
                    (r.get("source_selection") or {}).get("held_sources",[]))),
                "hold_inventory":source_hold_inventory(cases),
                "retained_official_metadata_count":sum((r.get("source_selection") or {}).get("retained_official_metadata_count",0) for r in cases),
                "retained_candidate_metadata_count":sum((r.get("source_selection") or {}).get("retained_candidate_metadata_count",0) for r in cases),
                "publication_authorized":False},
            "deferred_cases_this_run":sum(bool(r.get("deferred_by_family_hold")) for r in cases),
            "production_writes":0,
            "publication_authorized":False,"formal_acceptance":False,
            "journey_trial":journey_trial,"runtime_readiness":runtime_readiness,
            "live_latency":live_latency_summary(transport,stage_times),
            "route_gap_retest":route_gap_retest,
            "selfqa_report_sha256":__import__("hashlib").sha256(baseline_raw).hexdigest(),
            "national_reviewed_claim_delivery":national_delivery,
            "topical_review_bridge":topical_review,
            "scholarly_metadata_probe":scholarly_probe,
            "adaptive_selfqa":adaptive_selfqa,
            "manual_provenance_recheck":manual_provenance_recheck,
            "completed_research_answer_review":completed_research_answer_review,
            "national_coverage":national_coverage(rows,entries),
            "exact_claim_support_signals_this_run":sum(
                bool((r.get("answer_evidence_audit") or {}).get("exact_claim_support_signal")) for r in cases),
            "human_evidence_review":"REQUIRED","cases":cases,"entries":entries}
    report["integrity_receipt"]=seal_integrated_report(report)
    out=Path("qa-results/persona-live-research.json")
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    summary={k:v for k,v in report.items() if k not in {"cases","entries"}}
    summary["national_reviewed_claim_delivery"]={k:v for k,v in national_delivery.items()
                                                 if k!="depth_research_handoff"}
    summary["topical_review_bridge"]={k:v for k,v in topical_review.items() if k!="rows"}
    summary["adaptive_selfqa"]={
        "baseline":{k:v for k,v in adaptive_selfqa["baseline"].items() if k!="rows"},
        "challenge":{k:v for k,v in adaptive_selfqa["challenge"].items() if k not in {"rows","pairs","research_plans"}},
        "research_plans":len(adaptive_selfqa["challenge"]["research_plans"])}
    summary["manual_provenance_recheck"]={k:v for k,v in manual_provenance_recheck.items() if k!="details"}
    summary["completed_research_answer_review"]={k:v for k,v in completed_research_answer_review.items() if k!="rows"}
    print("INTEGRATED_INTERNET_QA "+json.dumps(summary,ensure_ascii=False))

if __name__=="__main__":
    main()
