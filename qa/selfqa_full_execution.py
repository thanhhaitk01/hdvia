"""Consume a complete sealed assignment in the existing research orchestrator.

Use only bounded free structured reference lookups for media. Background text,
indexed event plans and media associations are not verified current claims.
Everything is candidate-only, with research memory isolated in a temp root.
"""
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
from selfqa_research_queue import digest, require, json_bytes
from selfqa_feedback_loop import offline
from qa.selfqa_candidate_synthesis import load_receipt, consolidated_queue
from qa.selfqa_free_metadata_review import clean
from source_registry import free_reference_access, get_source
from provider_budget import provider_budget, remaining
from public_apis import PublicProvider
from media_warehouse import license_reuse_allowed, attribution_metadata_present

MAX_CALLS=2


def exact_media_ids(cases):
    # Both matching language pages must associate the exact label with the
    # same QID. A city/province conflict or missing QID is held, never guessed.
    media={r["subject"] for r in cases if r["domain"]=="MEDIA"}
    grouped=defaultdict(lambda:defaultdict(set))
    for row in cases:
        if row["subject"] not in media:
            continue
        for ref in row.get("references",[]):
            meta=ref.get("metadata_review",{})
            if (ref["title"]==row["subject"] and ref["source"] in {"wikipedia","wikivoyage"}
                    and meta.get("state")=="HOLD_QUESTION_SCOPE_AND_CURRENT_EVIDENCE"):
                qid=meta.get("wikidata_id")
                if isinstance(qid,str) and re.fullmatch(r"Q[1-9][0-9]*",qid):
                    grouped[row["subject"]][ref["source"]].add(qid)
    return {name:next(iter(s["wikipedia"])) for name,s in grouped.items()
            if len(s["wikipedia"])==1 and s["wikipedia"]==s["wikivoyage"]}


def read_media_links(ids, *, reader=None):
    if reader is None:
        def reader(source,params):
            require(free_reference_access(source)=="FREE_REFERENCE_CANDIDATE","Source not free")
            info=get_source(source)
            return PublicProvider(source,info["base_url"].removesuffix("/w/api.php"),
                                  info["attribution"]).get("/w/api.php",
                    {"format":"json","formatversion":2,"maxlag":5,**params},
                    timeout=8,max_attempts=1,follow_redirects=False)
    calls=0
    if not ids:
        return {},calls,"NO_EXACT_IDS"
    with provider_budget(24):
        if remaining()<1:
            return {},calls,"BUDGET_EXHAUSTED"
        result=reader("wikidata",{"action":"wbgetentities","ids":"|".join(sorted(set(ids.values()))),
                                "props":"labels|claims","languages":"vi"})
        calls+=1
        data=result.get("data")
        entities=data.get("entities") if isinstance(data,dict) else None
        if result.get("ok") is not True or not isinstance(entities,dict) or data.get("error"):
            return {},calls,"WIKIDATA_UNAVAILABLE"
        links=defaultdict(list)
        for name,qid in ids.items():
            entity=entities.get(qid)
            if not isinstance(entity,dict) or entity.get("id")!=qid or "missing" in entity:
                continue
            labels=entity.get("labels") or {}
            vi=labels.get("vi") or {}
            if vi.get("value")!=name:
                continue
            claims=(entity.get("claims") or {}).get("P18",[])
            if not isinstance(claims,list):
                continue
            for claim in claims:
                if not isinstance(claim,dict) or claim.get("rank") not in {"preferred","normal"}:
                    continue
                snak=claim.get("mainsnak") or {}
                val=snak.get("datavalue") or {}
                filename=val.get("value")
                if (snak.get("property")!="P18" or snak.get("snaktype")!="value"
                        or val.get("type")!="string" or not isinstance(filename,str)
                        or not 0<len(filename)<=240 or any(c in filename for c in "|\r\n\x00")
                        or not isinstance(claim.get("id"),str)
                        or not claim["id"].startswith(qid+"$")):
                    continue
                filename=filename.replace("_"," ")
                if filename not in {r["filename"] for r in links[name]}:
                    links[name].append({"qid":qid,"filename":filename,"statement_id":claim["id"]})
                if len(links[name])>=2:
                    break
        titles=sorted({"File:"+r["filename"] for rows in links.values() for r in rows})
        if not titles:
            return {},calls,"NO_STRUCTURED_IMAGE_LINK"
        if remaining()<1 or calls>=MAX_CALLS:
            return {},calls,"BUDGET_EXHAUSTED"
        result=reader("wikimedia_commons",{"action":"query","titles":"|".join(titles),
                    "prop":"info|imageinfo","iiprop":"url|sha1|timestamp|extmetadata",
                    "iiextmetadatafilter":"Artist|LicenseShortName|LicenseUrl|DateTimeOriginal",
                    "iiurlwidth":320})
        calls+=1
        data=result.get("data")
        pages=(data.get("query") or {}).get("pages") if isinstance(data,dict) else None
        if result.get("ok") is not True or not isinstance(pages,list) or data.get("error"):
            return {},calls,"COMMONS_UNAVAILABLE"
        by_title={p["title"].replace("_"," "):p for p in pages if isinstance(p,dict)
                  and isinstance(p.get("title"),str) and p.get("ns")==6 and "missing" not in p}
        out={}
        for name,rows in links.items():
            for row in rows:
                page=by_title.get("File:"+row["filename"],{})
                images=page.get("imageinfo") or []
                if not images or not isinstance(images[0],dict):
                    continue
                image=images[0]
                meta=image.get("extmetadata") or {}
                def value(k):
                    v=meta.get(k)
                    return clean(v.get("value")) if isinstance(v,dict) else ""
                license_name,artist=value("LicenseShortName"),value("Artist")
                sha=image.get("sha1")
                if not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{40}",sha):
                    continue
                out.setdefault(name,[]).append({**row,
                    "source_url":"https://commons.wikimedia.org/wiki/"+quote(page["title"].replace(" ","_")),
                    "wikidata_url":"https://www.wikidata.org/wiki/"+row["qid"],
                    "file_sha1":sha,"license":license_name,"artist":artist,
                    "capture_date_metadata":value("DateTimeOriginal"),
                    "rights_metadata_eligible":bool(license_reuse_allowed(license_name)
                         and attribution_metadata_present(license_name,artist)),
                    "pixel_verified":False,"verified":False,"published":False,
                    "state":"HOLD_PIXEL_IDENTITY_AND_RECENCY"})
        return out,calls,None


class RetainedCollector:
    """Adapter for the real pipeline; never use search leads as factual observations."""
    def __init__(self, media, source_rows):
        self.media=media
        self.rows=source_rows
    def collect(self,task,*,limit=5):
        row=self.rows[task["question_id"]]
        # Media association is a structured reference, not visual proof. Raw
        # evidence stays uncomparable and cannot independently verify a claim.
        sources=[]
        observations=[]
        if task["domain"]=="MEDIA":
            for entry in self.media.get(task["entity"],[])[:limit]:
                observations.append({"source":"wikidata","source_url":entry["wikidata_url"],
                    "entity":task["entity"],"entity_id":task["entity_id"],"domain":"MEDIA",
                    "claim_key":task["question"],"question":task["question"],
                    "value":{"title":entry["filename"],"id":entry["qid"]},
                    "confidence":0.55,"attribution":"Wikidata P18; not pixel proof"})
        return {"sources":sources,"observations":observations,
                "retained_reference_count":len(row.get("references",[])),
                "execution_ok":bool(observations)}


def execute(receipt,synthesis,media,*,orchestrator_factory=None):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from self_qa_loop import SelfQALoop, evaluate_case
    from knowledge_recognition import recognize
    from research_brain import ResearchBrain
    rows={r["case_id"]:r for r in receipt["cases"]}
    require(len(rows)==receipt["assigned"]==receipt["processed"],"Invalid full inventory")
    queue=synthesis["next_assignment"]
    require(queue["mode"]=="FULL_INVENTORY" and queue["publication_authorized"] is False
            and queue["new_external_calls_authorized"] is False
            and queue["tasks"]==consolidated_queue(synthesis["cases"])
            and set(rows)=={t["case_id"] for t in queue["tasks"]},"Unsealed assignment")
    tasks=[]
    task_rows={}
    unresolved=[]
    with offline(), TemporaryDirectory(prefix="hdvia-full-execution-") as tmp:
        root=Path(tmp)
        brain=ResearchBrain()
        for item in queue["tasks"]:
            row=rows[item["case_id"]]
            require(row["verified"] is False and row["published"] is False
                    and item["subject"]==row["subject"] and item["domain"]==row["domain"],
                    "Assignment scope mismatch")
            rec=recognize(row["question"])
            entities=rec.get("entities",[])
            if (len(entities)!=1 or rec.get("ambiguities") or rec.get("unresolved_specific")
                    or not entities[0].get("is_geographic") or entities[0].get("name")!=row["subject"]
                    or not entities[0].get("entity_id")
                    or entities[0].get("recognition_status")=="PENDING_OFFICIAL_RECONCILIATION"):
                unresolved.append({"case_id":item["case_id"],"domain":row["domain"],
                                   "state":"HOLD_IDENTITY","verified":False,"published":False})
                continue
            qid="selfqa:"+item["case_id"]
            task_rows[qid]=row
            tasks.append({"question_id":qid,"entity_id":entities[0]["entity_id"],
                          "entity":row["subject"],"domain":row["domain"],"question":row["question"],
                          "publication_policy":"REVIEW_REQUIRED",
                          "curator_approved_for_publication":False})
        plans=brain.plan(tasks,max_tasks=len(tasks) or 1)
        require(len(plans)==len(tasks),"Planner lost assignment")
        orch=(orchestrator_factory or IntelligenceOrchestrator)(root)
        orch.collector=RetainedCollector(media,task_rows)
        result=orch.execute_research_cycle({"research":{"tasks":plans}},max_tasks=len(plans) or 1)
        require(result["executed_tasks"]==len(plans) and result["promoted_claims"]==0
                and result["verified_claims"]==0,"Unexpected execution or publication")
        by_id={t["task_id"]:t for t in plans}
        output=list(unresolved)
        engine=SelfQALoop().engine
        for executed in result["collected"]:
            task=by_id[executed["task_id"]]
            row=task_rows[task["question_id"]]
            ev=executed["internet_pipeline"]["evidence"]
            candidate_media=media.get(row["subject"],[]) if row["domain"]=="MEDIA" else []
            try:
                with provider_budget(1.5):
                    answer=engine.answer(row["question"],allow_inline_research=False)
                check=evaluate_case(row["question"],row["domain"],answer)
                observed=str(answer.get("answer") or "")[:4000]
                failures=check["failures"]
            except Exception as exc:
                observed=""
                failures=[type(exc).__name__]
            output.append({"case_id":row["case_id"],"subject":row["subject"],"domain":row["domain"],
                           "question":row["question"],"actual_answer":observed,"retest_failures":failures,
                           "state":"HOLD_PIXEL_REVIEW" if candidate_media else "HOLD_REQUIRED_EVIDENCE",
                           "evidence_status":ev["status"],"research_evaluation":executed["evaluation"],
                           "media_candidates":candidate_media,"verified":False,"published":False})
        require(len(output)==len(rows) and {r["case_id"] for r in output}==set(rows),
                "Assignment incomplete")
        return {"assigned":len(rows),"processed":len(output),
                "orchestrator_executed":result["executed_tasks"],"identity_holds":len(unresolved),
                "followup_questions":result["followup_questions"],
                "candidate_claims":result["candidate_claims"],"verified":0,"published":0,
                "score_delta":0,"formal_acceptance":"LOCKED","cases":output}


def main():
    require(os.getenv("HDVIA_AUTOMATION_STOP","0")=="0","Paused")
    root=Path("qa-results")
    raw=(root/"retained-evidence-answer"/"selfqa-evidence-answer.json").read_bytes()
    receipt=load_receipt(raw)
    synthesis=json.loads((root/"selfqa-candidate-synthesis.json").read_bytes())
    require(synthesis["target_sha"]==os.environ["SELFQA_TARGET_SHA"]
            and synthesis["receipt_sha256"]==digest(raw)
            and synthesis["verified"]==synthesis["published"]==0,"Invalid synthesis")
    ids=exact_media_ids(receipt["cases"])
    media,calls,stop=read_media_links(ids)
    result=execute(receipt,synthesis,media)
    result.update(policy="FULL_ASSIGNMENT_REAL_ORCHESTRATOR_CANDIDATE_ONLY_V1",
                  target_sha=os.environ["SELFQA_TARGET_SHA"],
                  media_exact_qids=len(ids),media_subjects_with_new_links=len(media),
                  media_links=sum(map(len,media.values())),new_reference_calls=calls,
                  provider_stop=stop,states=dict(Counter(r["state"] for r in result["cases"])))
    (root/"selfqa-full-execution.json").write_bytes(json_bytes(result))
    print("SELFQA_FULL_EXECUTION "+json.dumps({k:v for k,v in result.items() if k!="cases"},ensure_ascii=False))


if __name__=="__main__":
    main()
