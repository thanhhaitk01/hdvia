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

def pick(report, excluded=()):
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
            if case["case_id"] not in excluded and case["role"]==role and not r.get("ok") and case["scope"]=="PROVINCE" and case["domain"] in THEMES:
                candidates.append(case)
        selected.extend(choose_diverse(candidates,places,domains,MAX_CASES//2))
    return selected

def choose_diverse(candidates,places,domains,limit):
    """Re-rank after every selection, preserving unique provinces and role quotas."""
    selected=[]
    while len(selected)<limit:
        eligible=[case for case in candidates if case["province_code"] not in places]
        if not eligible:break
        case=min(eligible,key=lambda r:(r["domain"] in domains,r["case_id"]))
        selected.append(case);places.add(case["province_code"]);domains.add(case["domain"])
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

# Section titles are a discovery signal, not proof of a factual claim.
SECTION_TERMS={
    "HISTORY":("lịch sử","hình thành","thời kỳ"),
    "PEOPLE":("danh nhân","nhân vật","người nổi tiếng"),
    "GEOGRAPHY":("địa lý","địa hình","vị trí địa lý"),
    "CULTURE":("văn hóa","phong tục","làng nghề"),
    "FOOD":("ẩm thực","đặc sản"),
    "RELIGION":("tôn giáo","tín ngưỡng"),
    "ARCHITECTURE":("kiến trúc","di tích","di sản"),
    "NATURE":("thiên nhiên","tự nhiên","địa chất","hệ sinh thái"),
    "FESTIVAL":("lễ hội",),
    "TOURISM":("du lịch","danh lam thắng cảnh"),
    "DESTINATION":("du lịch","địa lý","văn hóa"),
    "GUIDE":("lịch sử","văn hóa","du lịch"),
}
def section_signals(text,domain):
    """Inspect bounded article text in memory. Retain headings/digests only.
    A matched heading alone never establishes relevance to the actual question.
    """
    if not isinstance(text,str):
        return []
    matches=list(re.finditer(r"(?m)^\s*(={2,6})[ \t]*(.+?)[ \t]*\1[ \t]*$",text))
    records=[]
    terms=SECTION_TERMS.get(domain,())
    for index,match in enumerate(matches):
        heading=match.group(2).strip()
        key=normalize(heading)
        if not any((" "+normalize(term)+" ") in (" "+key+" ") for term in terms):
            continue
        # Include descendant sections, but stop before the next peer or parent.
        level=len(match.group(1))
        end=next((other.start() for other in matches[index+1:] if len(other.group(1))<=level),len(text))
        body=text[match.end():end].strip()
        if len(body)<40:
            continue
        records.append({"heading":heading[:160],"heading_level":level,"body_chars":len(body),
                        "body_sha256":hashlib.sha256(body.encode()).hexdigest(),
                        "review_status":"SECTION_CANDIDATE_ONLY"})
        if len(records)>=5:
            break
    return records

def article_authority_links(page):
    """Discovery metadata only: no external requests or claim validation."""
    from qa.persona_structured_references import authority_hosts,review_url
    hosts=authority_hosts()
    links=page.get("extlinks")
    out=[]
    for item in links[:50] if isinstance(links,list) else []:
        if not isinstance(item,dict):continue
        url=review_url(item.get("*") or item.get("url"),hosts)
        if url and url not in out:out.append(url)
        if len(out)>=12:break
    return out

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
            before_calls=len(calls)
            raw=get({"action":"query","list":"search","srsearch":query,"srlimit":3,"srprop":""})
            row["network_attempted"]=len(calls)>before_calls
            values=(raw or {}).get("query",{}).get("search",[])
            valid=select_references(values,case) if isinstance(values,list) else []
            row["search_candidate_count"]=len(values) if isinstance(values,list) else 0
            row["references"]=[{"page_id":r["pageid"],"title":r["title"][:250],
                "url":BASE+"/?curid="+str(r["pageid"]),"scope":"TITLE_CANDIDATE_ONLY"} for r in valid]
            if not valid:
                row["status"]="HOLD_NO_SCOPE_MATCH"
                continue
            # Read the article, not just the lead, within PublicProvider's
            # existing 2 MB response cap. One request; no extra provider calls.
            # TextExtracts wiki headings preserve the topical section boundary.
            page_id=valid[0]["pageid"]
            fetched=get({"action":"query","pageids":page_id,"prop":"info|pageprops|extracts|extlinks",
                         "explaintext":1,"exsectionformat":"wiki","ellimit":50})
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
                "article_chars":len(text),
                "authority_reference_urls":article_authority_links(page),
                "section_candidates":section_signals(text,case["domain"]),
                "disambiguation":"disambiguation" in (page.get("pageprops") or {}),
                "wikidata_id":((page.get("pageprops") or {}).get("wikibase_item")
                    if re.fullmatch(r"Q[1-9][0-9]{0,15}",str((page.get("pageprops") or {}).get("wikibase_item",""))) else None),
                "excerpt_sha256":hashlib.sha256(text.encode()).hexdigest() if text else None,
                "source_family":"Wikimedia","license":"CC BY-SA; source-specific attribution and terms apply",
                "checked_at":calls[-1].get("checked_at")}
            read=row["read"]
            if (reference_rank(title,case["subject"],case["domain"]) is None or read["disambiguation"]
                    or not read["revision"] or not read["excerpt_sha256"]):
                row["status"]="HOLD_SCOPE_OR_REVISION_UNRESOLVED"
            elif not read["section_candidates"]:
                row["status"]="HOLD_TOPIC_SECTION_MISSING"
            else:
                row["status"]="HOLD_IDENTITY_AND_FULL_EVIDENCE_REVIEW"
            read["revision_url"]=BASE+"/w/index.php?oldid="+str(rev) if type(rev) is int and rev>0 else None
            read["identity_verified"]=False
    return {"selected":len(cases),"attempted_cases":len(records),"request_count":len(calls),
            "successful_requests":sum(c["ok"] for c in calls),"reference_cases":sum(bool(r["references"]) for r in records),
            "read_cases":sum(bool(r.get("read")) for r in records),
            "section_candidate_cases":sum(bool((r.get("read") or {}).get("section_candidates")) for r in records),
            "article_authority_lead_cases":sum(bool((r.get("read") or {}).get("authority_reference_urls")) for r in records),
            "stopped_for_provider":stopped,
            "calls":calls,"cases":records,"verified_claims":0,"published_claims":0,"paid_model_calls":0}

def review_and_reanswer(report, research):
    """Retain unresolved tasks with precise review pointers. Re-answer using
    the actual engine, but never inject unreviewed prose or mark it verified.
    Before/after are the same exact questions, not separate rotating batches.
    """
    from conversation_engine import ConversationIntelligenceEngine
    from self_qa_loop import evaluate_case
    from selfqa_feedback_loop import offline
    source_by_domain={
        "HISTORY":"vietnam_heritage_database","CULTURE":"vietnam_heritage_database",
        "ARCHITECTURE":"vietnam_heritage_database","RELIGION":"vietnam_heritage_database",
        "GEOGRAPHY":"vietnam_statistics_yearbooks","PEOPLE":"vietnam_heritage_database",
        "NATURE":"vietnam_tourism_database","FOOD":"vietnam_tourism_database",
        "FESTIVAL":"vietnam_tourism_database","TOURISM":"vietnam_tourism_database",
        "DESTINATION":"vietnam_tourism_database","GUIDE":"vietnam_tourism_database",
    }
    from qa.persona_reference_handoff import build_reference_tasks
    before={r["case_id"]:r for r in report["results"]}
    queue=[];comparisons=[]
    with offline():
        engine=ConversationIntelligenceEngine()
        for row in research["cases"]:
            previous=before[row["case_id"]]
            source_id=source_by_domain.get(row["domain"])
            source=get_source(source_id) if source_id else {}
            # Independent family lead is not collection authorization.
            queue.append({"task_id":row["task_id"],"case_id":row["case_id"],
                          "entity_id":row["entity_id"],"question":row["question"],
                          "domain":row["domain"],"reference":row.get("read"),
                          "references":row["references"],"status":row["status"],
                          "structured_reference":row.get("structured_reference"),
                          "next_action":"REVIEW_EXACT_IDENTITY_AND_INDEPENDENT_SOURCE",
                          "reference_tasks":build_reference_tasks(row),
                          "independent_source_lead":{"source_id":source_id,"url":source.get("base_url"),
                                                     "access_policy":source.get("policy"),
                                                     "collected":False},
                          "publication_authorized":False})
            try:
                result=engine.answer(row["question"],allow_inline_research=False)
                evaluation=evaluate_case(row["question"],row["domain"],result)
                comparisons.append({"case_id":row["case_id"],"question":row["question"],
                    "before_status":previous.get("status"),"before_answer":previous.get("answer"),
                    "before_pass":bool(previous.get("ok")),"after_status":result.get("data_status"),
                    "after_answer":result.get("answer"),"after_pass":evaluation["ok"],
                    "after_failures":evaluation["failures"],
                    "candidate_injected":False,"new_approved_claims":0,
                    "interpretation":"CONTROL_REANSWER_WITHOUT_UNREVIEWED_CANDIDATES"})
            except Exception as exc:
                comparisons.append({"case_id":row["case_id"],"before_pass":bool(previous.get("ok")),
                    "after_pass":False,"after_status":"ERROR","error_type":type(exc).__name__,
                    "candidate_injected":False,"new_approved_claims":0})
    task_count=sum(len(row["reference_tasks"]) for row in queue)
    return {"review_queue":queue,"reanswers":comparisons,"reanswered":len(comparisons),
            "exact_reference_tasks":task_count,
            "cases_with_exact_reference_tasks":sum(bool(row["reference_tasks"]) for row in queue),
            "before_pass":sum(r["before_pass"] for r in comparisons),
            "after_pass":sum(r["after_pass"] for r in comparisons),
            "new_approved_claims":0,"publication_authorized":False}


def main():
    if os.environ.get("HDVIA_PERSONA_LIVE_QA")!="1" or os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GITHUB_RUN_ATTEMPT")!="1":
        raise RuntimeError("Explicit isolated first-attempt QA required")
    source=get_source("wikipedia")
    if not allowed_for_auto("wikipedia") or source.get("base_url")!=BASE+"/w/api.php":
        raise RuntimeError("Reference provider not authorized")
    report=json.loads(Path("qa-results/rotating-knowledge-qa.json").read_text(encoding="utf8"))
    from qa.persona_progress import load_previous,advance
    previous=load_previous(report)
    results=discover(pick(report,set(previous)),PublicProvider("wikipedia",BASE,source["attribution"]))
    result={"target_sha":report["target_sha"],"run_number":report["run_number"],
            "policy":"BOUNDED_LIVE_REFERENCE_RESEARCH_ONLY","provider_policy_url":POLICY_URL,**results,
            "production_writes":0,"formal_acceptance":False}
    from qa.persona_structured_references import collect_structured_references
    # A separate single batch request, not a retry or reset of the article
    # allowance. Stop all further collection if the first provider refused.
    result["structured_review"]=collect_structured_references(results)
    result["review_loop"]=review_and_reanswer(report,results)
    result["progress"]=advance(report,previous,result)
    Path("qa-results/persona-live-research.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PERSONA_LIVE_RESEARCH "+json.dumps({k:v for k,v in result.items() if k not in {"cases","calls","review_loop","structured_review","progress"}},ensure_ascii=False))
    print("PERSONA_STRUCTURED_REVIEW "+json.dumps({k:v for k,v in result["structured_review"].items() if k!="records"},ensure_ascii=False))
    print("PERSONA_REVIEW_LOOP "+json.dumps({k:v for k,v in result["review_loop"].items() if k not in {"review_queue","reanswers"}},ensure_ascii=False))
    print("PERSONA_PROGRESS "+json.dumps({k:v for k,v in result["progress"].items() if k!="entries"},ensure_ascii=False))

if __name__=="__main__":
    main()
