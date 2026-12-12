"""Bounded online research for public, synthetic persona questions.

Read-only Wikimedia search and exact page revision metadata. Search results
and article coverage signals are references, not verified claims. No private
questions, credentials, commercial scraping, production writes or paid models.
A separate, non-renewable per-run allowance does not reset the scoped-live lane.
"""
import hashlib,json,os,re
from pathlib import Path
from collections import Counter
from knowledge_recognition import normalize
from province_data import PROVINCES_CURRENT
from provider_budget import provider_budget,remaining
from research_brain import ResearchBrain
from source_registry import get_source,allowed_for_auto
from public_apis import PublicProvider

MAX_CASES=6
MAX_CALLS=12
THEMES={"HISTORY":"lịch sử","CULTURE":"văn hóa","FOOD":"ẩm thực","GEOGRAPHY":"địa lý",
        "PEOPLE":"danh nhân","RELIGION":"tín ngưỡng","ARCHITECTURE":"kiến trúc",
        "NATURE":"thiên nhiên","FESTIVAL":"lễ hội","TOURISM":"du lịch","DESTINATION":"du lịch",
        "GUIDE":"du lịch"}
BASE="https://vi.wikipedia.org"
POLICY_URL="https://www.mediawiki.org/wiki/API:Etiquette/en"

def pick(report):
    # Match the sealed generated bank, never send arbitrary user input.
    from qa.rotating_knowledge_qa import pool,select
    rows,rotation=select(pool(),report["run_number"])
    if report["pool_sha256"]!=rotation["pool_sha256"] or report.get("target_sha")!=os.environ.get("SELFQA_TARGET_SHA"):
        raise ValueError("QA receipt mismatch")
    original={r["case_id"]:r for r in rows}
    actual=report["results"]
    if len(actual)!=300 or {r["case_id"] for r in actual}!=set(original):
        raise ValueError("Incomplete evaluation receipt")
    selected=[];places=set();domains=set()
    for role in ("GUIDE","TRAVELER"):
        candidates=[]
        for r in actual:
            case=original[r["case_id"]]
            if any(r.get(k)!=case.get(k) for k in ("question","domain","role","subject","province_code","scope")):
                raise ValueError("Case provenance mismatch")
            if case["role"]==role and not r.get("ok") and case["scope"]=="PROVINCE" and case["domain"] in THEMES:
                candidates.append(case)
        candidates.sort(key=lambda r:(r["domain"] in domains,r["case_id"]))
        count=0
        for case in candidates:
            if case["province_code"] in places:continue
            selected.append(case);places.add(case["province_code"]);domains.add(case["domain"])
            count+=1
            if count==MAX_CASES//2:break
    return selected

def search_plan(case):
    p=next((p for p in PROVINCES_CURRENT if str(p["code"])==case["province_code"]),None)
    if p is None or p["name"]!=case["subject"] or case["domain"] not in THEMES:
        raise ValueError("Unsupported scope")
    task,=ResearchBrain().plan([{"entity_id":"adm:"+str(p["code"]),"entity":p["name"],
        "question":case["question"],"domain":case["domain"],"publication_policy":"REVIEW_REQUIRED",
        "curator_approved_for_publication":False}],max_tasks=1)
    # Search broad public topic, not transcript. Preserve exact province ID
    # separately; a similarly named article cannot prove current boundaries.
    return task,p["name"]+" "+THEMES[case["domain"]]

def reference_rank(title,subject,domain):
    """Title-level triage only. Reject unrelated or explicitly narrower/old
    administrative subjects; exact bare-name match still needs scope review."""
    name=normalize(subject)
    bare=re.sub(r"^(?:tỉnh|thành phố) ","",name)
    t=normalize(title)
    if not bare or (" "+bare+" ") not in (" "+t+" "):
        return None
    # Wikipedia titles with city/district qualifiers are not province-wide
    # profiles, even when the intro mentions the containing province.
    if re.search(r"\((?:thành phố(?: thuộc tỉnh)?|huyện|thị xã|quận|xã|phường|tỉnh cũ)\)",str(title),re.I):
        return None
    if t==name:return 0
    if t==bare:return 1
    if t==bare+" tỉnh" and name.startswith("tỉnh "):return 2
    theme=normalize(THEMES[domain])
    if t==theme+" "+bare or t==bare+" "+theme or t=="du lịch "+bare:return 3
    # Other related items may be leads, but don't use them as the province
    # profile without a typed relation and source review.
    return None

def select_references(values,case):
    ranked=[];seen=set()
    for r in values[:3]:
        if not isinstance(r,dict) or type(r.get("pageid")) is not int or r["pageid"]<=0 or not isinstance(r.get("title"),str):
            continue
        rank=reference_rank(r["title"],case["subject"],case["domain"])
        if rank is None or r["pageid"] in seen:continue
        seen.add(r["pageid"]);ranked.append((rank,r))
    return [r for _,r in sorted(ranked,key=lambda item:item[0])]

def discover(cases,provider):
    calls=[];records=[];stopped=False
    def get(params):
        nonlocal stopped
        if stopped or len(calls)>=MAX_CALLS or remaining() is not None and remaining()<1:
            return None
        data=provider.get("/w/api.php",{**params,"format":"json","maxlag":5},
                          timeout=6,max_attempts=1,follow_redirects=False)
        raw=data.get("data")
        error=raw.get("error") if isinstance(raw,dict) else None
        error_code=error.get("code") if isinstance(error,dict) else None
        calls.append({"action":params["action"],"operation":params.get("list") or params.get("prop"),
            "ok":data.get("ok") is True and not error,"http_status":data.get("status_code"),
            "failure_class":data.get("failure_class"),"api_error":error_code,
            "checked_at":data.get("fetched_at"),"attempts":data.get("attempts")})
        if data.get("status_code") in {403,429,503} or error_code in {"maxlag","ratelimited","readonly"}:
            stopped=True
        return raw if data.get("ok") is True and isinstance(raw,dict) and not error else None
    with provider_budget(80):
        for case in cases[:MAX_CASES]:
            task,query=search_plan(case)
            row={"case_id":case["case_id"],"role":case["role"],"entity_id":task["entity_id"],
                 "domain":case["domain"],"question":case["question"],"search_query":query,
                 "task_id":task["task_id"],"references":[],"status":"HOLD_REFERENCE_SEARCH",
                 "verified":False,"publication_authorized":False}
            records.append(row)
            raw=get({"action":"query","list":"search","srsearch":query,"srlimit":3,"srprop":""})
            values=(raw or {}).get("query",{}).get("search",[])
            valid=select_references(values,case) if isinstance(values,list) else []
            row["search_candidate_count"]=len(values) if isinstance(values,list) else 0
            row["references"]=[{"page_id":r["pageid"],"title":r["title"][:250],
                "url":BASE+"/?curid="+str(r["pageid"]),"scope":"TITLE_CANDIDATE_ONLY"} for r in valid]
            if not valid:
                row["status"]="HOLD_NO_SCOPE_MATCH"
                continue
            # Read the best retained page, no redirects. Do not retain copied text.
            page_id=valid[0]["pageid"]
            fetched=get({"action":"query","pageids":page_id,"prop":"info|pageprops|extracts",
                         "explaintext":1,"exintro":1,"exchars":1200})
            pages=(fetched or {}).get("query",{}).get("pages",{})
            page=pages.get(str(page_id)) if isinstance(pages,dict) else None
            if not isinstance(page,dict) or page.get("pageid")!=page_id or "missing" in page:
                row["status"]="HOLD_REFERENCE_READ";continue
            text=page.get("extract","")
            if not isinstance(text,str):text=""
            title=page.get("title","")
            rev=page.get("lastrevid")
            row["read"]={"page_id":page_id,"revision":rev if type(rev) is int else None,
                "source_url":BASE+"/?curid="+str(page_id),"title":str(title)[:250],
                "title_matches_subject":normalize(title)==normalize(case["subject"]),
                "subject_mentioned":bool(normalize(case["subject"]) and normalize(case["subject"]) in normalize(text)),
                "topic_mentioned":normalize(THEMES[case["domain"]]) in normalize(text),
                "disambiguation":"disambiguation" in (page.get("pageprops") or {}),
                "excerpt_sha256":hashlib.sha256(text.encode()).hexdigest() if text else None,
                "source_family":"Wikimedia","license":"CC BY-SA; source-specific attribution and terms apply",
                "checked_at":calls[-1].get("checked_at")}
            read=row["read"]
            if (reference_rank(title,case["subject"],case["domain"]) is None or read["disambiguation"]
                    or not read["revision"] or not read["excerpt_sha256"]):
                row["status"]="HOLD_SCOPE_OR_REVISION_UNRESOLVED"
            elif not read["topic_mentioned"]:
                row["status"]="HOLD_TOPIC_EVIDENCE_MISSING"
            else:
                row["status"]="HOLD_IDENTITY_AND_FULL_EVIDENCE_REVIEW"
            read["revision_url"]=BASE+"/w/index.php?oldid="+str(rev) if type(rev) is int and rev>0 else None
            read["identity_verified"]=False
    return {"selected":len(cases),"attempted_cases":len(records),"request_count":len(calls),
            "successful_requests":sum(c["ok"] for c in calls),"reference_cases":sum(bool(r["references"]) for r in records),
            "read_cases":sum(bool(r.get("read")) for r in records),"stopped_for_provider":stopped,
            "calls":calls,"cases":records,"verified_claims":0,"published_claims":0,"paid_model_calls":0}

def main():
    if os.environ.get("HDVIA_PERSONA_LIVE_QA")!="1" or os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GITHUB_RUN_ATTEMPT")!="1":
        raise RuntimeError("Explicit isolated first-attempt QA required")
    source=get_source("wikipedia")
    if not allowed_for_auto("wikipedia") or source.get("base_url")!=BASE+"/w/api.php":
        raise RuntimeError("Reference provider not authorized")
    report=json.loads(Path("qa-results/rotating-knowledge-qa.json").read_text(encoding="utf8"))
    results=discover(pick(report),PublicProvider("wikipedia",BASE,source["attribution"]))
    result={"target_sha":report["target_sha"],"run_number":report["run_number"],
            "policy":"BOUNDED_LIVE_REFERENCE_RESEARCH_ONLY","provider_policy_url":POLICY_URL,**results,
            "production_writes":0,"formal_acceptance":False}
    Path("qa-results/persona-live-research.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PERSONA_LIVE_RESEARCH "+json.dumps({k:v for k,v in result.items() if k not in {"cases","calls"}},ensure_ascii=False))

if __name__=="__main__":
    main()
