"""Consume the complete retained research receipt, read exact-page context once,
and generate a consolidated evidence-aware answer audit without publication."""
import json
import os
from collections import Counter
from pathlib import Path
from selfqa_research_queue import build_handoff, digest, require, json_bytes
from qa.selfqa_total_gap_assignment import finish_all
from source_registry import free_reference_access, get_source, public_reference_leads
from public_apis import PublicProvider
from provider_budget import provider_budget, remaining
from selfqa_feedback_loop import offline
from urllib.parse import quote

RECEIPT_SHA = "69ccc3033bd083dd7879f31165794110bd0b4614da4f1b8c8b0a6fa9303230e5"
RECEIPT_TARGET = "e09a0c2dd5044045be104761abdfe06556921970"
MAX_CALLS = 4
TEXT_SOURCES = {"wikipedia":"https://vi.wikipedia.org/wiki/",
                "wikivoyage":"https://vi.wikivoyage.org/wiki/"}


def retained(raw):
    require(digest(raw)==RECEIPT_SHA,"Retained receipt digest mismatch")
    doc=json.loads(raw)
    require(doc["target_sha"]==RECEIPT_TARGET and doc["assigned"]==doc["processed"]==66
            and len(doc["cases"])==66 and doc["verified"]==doc["published"]==0,
            "Invalid prior report")
    refs,links={},{}
    for row in doc["cases"]:
        require(row["verified"] is False and row["published"] is False,
                "Unexpected prior case authority")
        require(row["case_id"] not in links,"Duplicate case")
        keys=links[row["case_id"]]=set()
        for ref in row["references"]:
            key=(ref["source"],ref["page_id"])
            require(ref["source"] in {*TEXT_SOURCES,"wikimedia_commons"}
                    and type(key[1]) is int and key[1]>0,"Invalid retained reference")
            require(ref.get("metadata_review",{}).get("verified") is False
                    and ref["metadata_review"].get("published") is False,
                    "Unexpected reference authority")
            require(key not in refs or refs[key]==ref,"Conflicting retained references")
            refs[key]=ref
            keys.add(key)
    require(len(refs)==76,"Reference count mismatch")
    return refs,links


def norm(value):
    return " ".join(str(value or "").casefold().split())


def exact_text_plan(review, refs, links):
    selected=set()
    for row in review["rows"]:
        if not row.get("entity_id") or row["domain"]=="MEDIA":
            continue
        for key in links.get(row["case_id"],set()):
            ref=refs[key]
            meta=ref["metadata_review"]
            if (key[0] in TEXT_SOURCES and norm(ref["title"])==norm(row["subject"])
                    and type(meta.get("revision")) is int and meta["revision"]>0
                    and meta.get("state")=="HOLD_QUESTION_SCOPE_AND_CURRENT_EVIDENCE"):
                selected.add(key)
    return sorted(selected)


def read_context(keys, refs, *, reader=None):
    if reader is None:
        def reader(source,ids):
            require(source in TEXT_SOURCES and free_reference_access(source)=="FREE_REFERENCE_CANDIDATE",
                    "Unapproved source")
            info=get_source(source)
            return PublicProvider(source,info["base_url"].removesuffix("/w/api.php"),
                                  info["attribution"]).get("/w/api.php",
                {"action":"query","pageids":"|".join(map(str,ids)),"prop":"info|pageprops|extracts",
                 "exintro":1,"explaintext":1,"exchars":700,"exlimit":10,
                 "format":"json","formatversion":2,"maxlag":5},
                timeout=8,max_attempts=1,follow_redirects=False)
    grouped={}
    for source,pid in keys:
        grouped.setdefault(source,[]).append(pid)
    output={}
    calls=0
    stop=None
    with provider_budget(38):
        for source,ids in sorted(grouped.items()):
            for start in range(0,len(ids),10):
                if calls>=MAX_CALLS or remaining()<1:
                    return output,calls,"BUDGET_EXHAUSTED"
                batch=ids[start:start+10]
                payload=reader(source,batch)
                calls+=1
                data=payload.get("data")
                query=data.get("query") if isinstance(data,dict) else None
                pages=query.get("pages") if isinstance(query,dict) else None
                if payload.get("ok") is not True or not isinstance(pages,list) or data.get("error"):
                    return output,calls,"PROVIDER_UNAVAILABLE_OR_LIMIT"
                for page in pages:
                    if (not isinstance(page,dict) or type(page.get("pageid")) is not int
                            or page["pageid"] not in batch):
                        continue
                    key=(source,page["pageid"])
                    ref=refs[key]
                    props=page.get("pageprops") or {}
                    text=page.get("extract")
                    if ("missing" in page or page.get("ns")!=0 or page.get("title")!=ref["title"]
                            or not isinstance(props,dict) or "disambiguation" in props
                            or page.get("lastrevid")!=ref["metadata_review"]["revision"]
                            or not isinstance(text,str) or not text.strip()):
                        continue
                    output[key]={"source":source,"page_id":key[1],"title":ref["title"],
                                 "revision":page["lastrevid"],"extract":text[:700],
                                 "source_url":TEXT_SOURCES[source]+quote(ref["title"].replace(" ","_")),
                                 "license":"CC BY-SA; retain revision and attribution",
                                 "status":"BACKGROUND_REFERENCE_ONLY","verified":False,
                                 "current_claim":False,"published":False}
    return output,calls,stop


def enrich_rows(rows,review,contexts,links):
    from event_reference_leads import event_leads_for_task
    assignments={r["case_id"]:r for r in review["rows"]}
    with offline():
        for row in rows:
            task=assignments[row["case_id"]]
            domain=row["domain"]
            scoped=[contexts[k] for k in sorted(links.get(row["case_id"],set()))
                    if k in contexts and norm(contexts[k]["title"])==norm(row["subject"])]
            if domain=="MEDIA":
                scoped=[]
            row["background_references"]=scoped
            row["official_reference_leads"]=public_reference_leads(domain)
            row["event_reference_leads"]=event_leads_for_task(
                {"domain":domain,"entity_id":task.get("entity_id")})
            requirements={
                "MEDIA":"Exact visual identity, file provenance, rights and capture date; latest additionally requires recency comparison.",
                "CURRENT":"Publisher dated change, exact subject and effective period.",
                "FESTIVAL":"Organizer-confirmed event, date, location, activities and cancellation status.",
                "SERVICE":"Named service, exact address and independently confirmed current operation.",
                "SAFETY":"Current authoritative warning, applicability, geography and validity period.",
                "WEATHER":"Fresh forecast for exact location and requested dates.",
            }
            row["required_evidence"]=requirements.get(domain,"Exact question-specific claim and independent evidence.")
            # Give the research answer access to the retained references, but
            # keep background and current factual claims separate. Do not pass
            # candidate prose into the formal answer evaluator.
            row["research_answer"]={
                "base_answer":row.get("candidate_answer",""),
                "reference_context":[{"source":r["source"],"source_url":r["source_url"],
                                      "revision":r["revision"],"background_excerpt":r["extract"]}
                                     for r in scoped],
                "missing_evidence":row["required_evidence"],
                "current_fact_verified":False,"publication_authorized":False}
    return rows


def main():
    require(os.getenv("HDVIA_AUTOMATION_STOP","0")=="0","Paused")
    root=Path("qa-results")
    report_raw=Path("data/self_qa/latest_report.json").read_bytes()
    handoff_raw=(root/"selfqa-handoff.json").read_bytes()
    review_raw=(root/"selfqa-cross-engine-source-review.json").read_bytes()
    report,handoff,review=map(json.loads,(report_raw,handoff_raw,review_raw))
    target=os.environ["SELFQA_TARGET_SHA"]
    require(handoff==build_handoff(report_raw,event_sha=handoff["event_sha"],
                                   checkout_sha=target,target_sha=target)
            and review["target_sha"]==target and review["handoff_sha256"]==digest(handoff_raw)
            and review["report_sha256"]==digest(report_raw)
            and review["verified"]==review["published"]==0,"Unsealed inputs")
    raw=(root/"retained-total-gap"/"selfqa-total-gap-assignment.json").read_bytes()
    refs,links=retained(raw)
    keys=exact_text_plan(review,refs,links)
    contexts,calls,stop=read_context(keys,refs)
    rows=enrich_rows(finish_all(report,handoff,review,refs,links),review,contexts,links)
    summary={"policy":"EVIDENCE_AWARE_FULL_ASSIGNMENT_CANDIDATE_ONLY_V1","target_sha":target,
             "assigned":len(handoff["cases"]),"processed":len(rows),"baseline_passed":report["passed"],
             "retained_references":len(refs),"repeated_metadata_calls":0,
             "exact_text_pages_planned":len(keys),"exact_text_pages_read":len(contexts),
             "new_reference_calls":calls,"provider_stop":stop,
             "research_answers":sum(bool(r["research_answer"]["base_answer"]) for r in rows),
             "cases_with_background":sum(bool(r["background_references"]) for r in rows),
             "cases_with_official_leads":sum(bool(r["official_reference_leads"]) for r in rows),
             "cases_with_event_leads":sum(bool(r["event_reference_leads"]) for r in rows),
             "states":dict(Counter(r["state"] for r in rows)),
             "verified":0,"published":0,"score_delta":0,"formal_acceptance":"LOCKED",
             "receipt_sha256":digest(raw)}
    (root/"selfqa-evidence-answer.json").write_bytes(json_bytes({**summary,"cases":rows}))
    print("SELFQA_EVIDENCE_ANSWER "+json.dumps(summary,ensure_ascii=False))


if __name__=="__main__":
    main()
