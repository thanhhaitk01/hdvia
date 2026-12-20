"""Single sealed assignment: review all failed cases, reuse sources, answer and retest.
Reference evidence is staged, never silently promoted into verified production facts.
"""
import json
import os
from collections import Counter
from pathlib import Path
from selfqa_research_queue import build_handoff, digest, require, json_bytes
from selfqa_feedback_loop import offline
from qa.selfqa_free_metadata_review import RECEIPT, groups
from qa.selfqa_free_remaining_discovery import query_key
from source_registry import free_reference_access, get_source
from provider_budget import provider_budget, remaining
from public_apis import PublicProvider

OLD_METADATA = Path("qa/fixtures/selfqa_free_metadata_48901064149.json")
NEW_DISCOVERY = Path("qa/fixtures/selfqa_free_remaining_48902702604.json")
NEW_TARGET = "9cdb63488f483bd3bb3d815770583d9688d5c180"
MAX_READS = 12


def assemble(old, metadata, new):
    groups(old)
    prior = old["receipt"]
    require(metadata["producer_run_id"] == 48901064149
            and metadata["receipt"]["verified"] == metadata["receipt"]["published"] == 0,
            "Invalid metadata receipt")
    require(new["producer_run_id"] == 48902702604
            and new["summary"]["target_sha"] == NEW_TARGET
            and new["summary"]["attempted_calls"] == len(new["results"]) == 24
            and new["summary"]["deferred_queries"] == 0
            and new["summary"]["verified"] == new["summary"]["published"] == 0,
            "Invalid continuation receipt")
    leads = {}
    refs = {}
    done = set()
    for row in prior["results"] + new["results"]:
        require(row["http_status"] == 200 and row["verified"] is False
                and row["published"] is False and len(row["leads"]) <= 3,
                "Invalid discovery result")
        require(row["source"] in {"wikipedia","wikivoyage","wikimedia_commons"},
                "Unexpected source")
        done.add(query_key(row))
        for lead in row["leads"]:
            key = (row["source"], lead["page_id"])
            require(type(key[1]) is int and key[1] > 0 and isinstance(lead["title"],str)
                    and 0 < len(lead["title"]) <= 300, "Invalid reference")
            ref = refs.setdefault(key, {"source":key[0],"page_id":key[1],"title":lead["title"]})
            require(ref["title"] == lead["title"],"Conflicting titles")
            for cid in row["case_ids"]:
                leads.setdefault(cid,set()).add(key)
    for row in metadata["receipt"]["rows"]:
        key=(row["source"],row["page_id"])
        require(key in refs and row["verified"] is False and row["published"] is False,
                "Unlinked metadata")
        refs[key]["metadata_review"] = row
    return refs, leads, done


def read_metadata(refs, *, reader=None):
    if reader is None:
        def reader(source, ids):
            require(free_reference_access(source) == "FREE_REFERENCE_CANDIDATE", "Unapproved source")
            info=get_source(source)
            params={"action":"query","pageids":"|".join(map(str,ids)),
                    "format":"json","formatversion":2,"maxlag":5}
            if source == "wikimedia_commons":
                params.update(prop="info|imageinfo",iiprop="url|sha1|timestamp|extmetadata",
                              iiextmetadatafilter="Artist|LicenseShortName|LicenseUrl|DateTimeOriginal")
            else:
                params.update(prop="info|pageprops",ppprop="wikibase_item|disambiguation")
            return PublicProvider(source,info["base_url"].removesuffix("/w/api.php"),
                                  info["attribution"]).get("/w/api.php",params,
                                  timeout=8,max_attempts=1,follow_redirects=False)
    pending={}
    for (source,pid),ref in refs.items():
        if "metadata_review" not in ref:
            pending.setdefault(source,[]).append(pid)
    reads=0
    stopped=None
    with provider_budget(105):
        for source,ids in sorted(pending.items()):
            ids=sorted(ids)
            for start in range(0,len(ids),12):
                if reads >= MAX_READS or remaining() < 1:
                    return reads,"BUDGET_EXHAUSTED"
                batch=ids[start:start+12]
                payload=reader(source,batch)
                reads+=1
                data=payload.get("data")
                pages=(data.get("query") or {}).get("pages") if isinstance(data,dict) and isinstance(data.get("query"),dict) else None
                if payload.get("ok") is not True or not isinstance(pages,list) or data.get("error"):
                    return reads,"PROVIDER_UNAVAILABLE_OR_LIMIT"
                for page in pages:
                    if not isinstance(page,dict) or type(page.get("pageid")) is not int or page["pageid"] not in batch:
                        continue
                    ref=refs[(source,page["pageid"])]
                    if ("missing" in page or page.get("title") != ref["title"]
                            or page.get("ns") != (6 if source == "wikimedia_commons" else 0)
                            or type(page.get("lastrevid")) is not int or page["lastrevid"] <= 0):
                        continue
                    row={"revision":page["lastrevid"],"verified":False,"published":False}
                    if source=="wikimedia_commons":
                        from qa.selfqa_free_metadata_review import clean
                        from media_warehouse import license_reuse_allowed, attribution_metadata_present
                        images=page.get("imageinfo")
                        image=images[0] if isinstance(images,list) and images and isinstance(images[0],dict) else {}
                        meta=image.get("extmetadata")
                        meta=meta if isinstance(meta,dict) else {}
                        def val(k):
                            field=meta.get(k)
                            return clean(field.get("value")) if isinstance(field,dict) else ""
                        license_name,artist=val("LicenseShortName"),val("Artist")
                        row.update(license=license_name,artist=artist,capture_date_metadata=val("DateTimeOriginal"),
                                   file_sha1=clean(image.get("sha1")),pixel_review="PENDING",
                                   state="HOLD_PIXEL_AND_ENTITY_REVIEW" if license_reuse_allowed(license_name)
                                   and attribution_metadata_present(license_name,artist) else "HOLD_RIGHTS_OR_ATTRIBUTION")
                    else:
                        props=page.get("pageprops")
                        props=props if isinstance(props,dict) else {}
                        row.update(wikidata_id=props.get("wikibase_item"),
                                   state="HOLD_DISAMBIGUATION" if "disambiguation" in props
                                   else "HOLD_QUESTION_SCOPE_AND_CURRENT_EVIDENCE")
                    ref["metadata_review"]=row
    return reads,stopped


def finish_all(report, handoff, review, refs, links, *, answer=None, evaluate=None):
    from self_qa_loop import SelfQALoop,evaluate_case
    from qa.selfqa_cross_engine_source_review import exact_scope
    if answer is None:
        engine=SelfQALoop().engine
        answer=lambda q:engine.answer(q,allow_inline_research=False)
    evaluate=evaluate or evaluate_case
    cases={row["case_id"]:row for row in handoff["cases"]}
    assignments={row["case_id"]:row for row in review["rows"]}
    require(set(cases)==set(assignments) and len(cases)==report["failed"],"Incomplete assignment")
    rows=[]
    with offline():
        for baseline in report["failures"]:
            subject,domain,question=baseline["entity_name"],baseline["expected_domain"],baseline["query"]
            cid=digest(json.dumps([subject,domain,question],ensure_ascii=False).encode())
            require(cid in cases and cases[cid]["subject"]==subject and cases[cid]["domain"]==domain,
                    "Case identity mismatch")
            row={"case_id":cid,"subject":subject,"domain":domain,"question":question,
                 "prior_failures":baseline["failures"],"references":[refs[k] for k in sorted(links.get(cid,set()))],
                 "verified":False,"published":False}
            if not exact_scope(question,subject):
                row["state"]="HOLD_IDENTITY"
            else:
                try:
                    with provider_budget(1.5):
                        result=answer(question)
                    check=evaluate(question,domain,result)
                    row.update(candidate_answer=str(result.get("answer") or "")[:4000],
                               answer_data_status=result.get("data_status"),
                               retest_pass=bool(check["ok"]),retest_failures=check["failures"])
                    # Even a passing offline format/answer check is not proof
                    # of fresh operations, pixel identity, or independently verified claims.
                    row["state"]=("HOLD_PIXEL_REVIEW" if cases[cid]["layer"]=="MEDIA_REVIEW"
                                  else "HOLD_LIVE_OR_QUESTION_EVIDENCE" if cases[cid]["layer"]=="DYNAMIC_OR_OPERATIONAL"
                                  else "HOLD_CLAIM_REVIEW")
                except Exception as exc:
                    row.update(state="HOLD_ANSWER_EXECUTION",error_type=type(exc).__name__)
            rows.append(row)
    require({r["case_id"] for r in rows}==set(cases),"Not all assigned cases returned")
    return rows


def main():
    require(os.getenv("HDVIA_AUTOMATION_STOP","0")=="0","Paused")
    root=Path("qa-results")
    report_raw=Path("data/self_qa/latest_report.json").read_bytes()
    handoff_raw=(root/"selfqa-handoff.json").read_bytes()
    review_raw=(root/"selfqa-cross-engine-source-review.json").read_bytes()
    report,handoff,review=map(json.loads,(report_raw,handoff_raw,review_raw))
    target=os.environ["SELFQA_TARGET_SHA"]
    require(handoff==build_handoff(report_raw,event_sha=handoff["event_sha"],checkout_sha=target,target_sha=target)
            and review["target_sha"]==target and review["handoff_sha256"]==digest(handoff_raw)
            and review["report_sha256"]==digest(report_raw),"Unsealed inputs")
    refs,links,_=assemble(*(json.loads(p.read_bytes()) for p in (RECEIPT,OLD_METADATA,NEW_DISCOVERY)))
    reads,stop=read_metadata(refs)
    rows=finish_all(report,handoff,review,refs,links)
    summary={"policy":"FULL_GAP_ASSIGNMENT_CANDIDATE_ONLY_V1","target_sha":target,
             "assigned":len(handoff["cases"]),"processed":len(rows),"baseline_passed":report["passed"],
             "unique_references":len(refs),"metadata_available":sum("metadata_review" in v for v in refs.values()),
             "new_metadata_calls":reads,"provider_stop":stop,
             "candidate_answers":sum(bool(r.get("candidate_answer")) for r in rows),
             "offline_retest_pass":sum(r.get("retest_pass",False) for r in rows),
             "states":dict(Counter(r["state"] for r in rows)),
             "verified":0,"published":0,"score_delta":0,"formal_acceptance":"LOCKED"}
    (root/"selfqa-total-gap-assignment.json").write_bytes(json_bytes({**summary,"cases":rows}))
    print("SELFQA_TOTAL_GAP_ASSIGNMENT "+json.dumps(summary,ensure_ascii=False))


if __name__=="__main__":
    main()
