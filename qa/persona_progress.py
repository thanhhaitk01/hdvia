"""Retain isolated persona research attempts across successful PR runs.

Artifacts are untrusted metadata, not execution instructions or approved facts.
Match all cases against the generated public question bank; never replay
arbitrary text or URLs. Old cases get bounded offline regression rechecks.
"""
import json,os,re,subprocess,sys
from pathlib import Path

REPO="thanhhaitk01/hdvia"
BRANCH="qa/issue-59-release-gate"
WORKFLOW=".github/workflows/hdvia-continuous-self-qa.yml"
PREVIOUS=Path("qa-results/persona-previous/persona-live-research.json")
MAX_ENTRIES=1200
MAX_RETEST=6

def select_run(runs,ancestors,number):
    allowed=set(ancestors)
    eligible=[]
    for row in runs if isinstance(runs,list) else []:
        if not isinstance(row,dict):continue
        if (row.get("head_sha") not in allowed or row.get("head_branch")!=BRANCH
                or (row.get("head_repository") or {}).get("full_name")!=REPO
                or (row.get("repository") or {}).get("full_name")!=REPO
                or row.get("event")!="pull_request" or row.get("conclusion")!="success"
                or row.get("run_attempt")!=1 or row.get("path","").split("@")[0]!=WORKFLOW):
            continue
        if type(row.get("id")) is not int or row["id"]<=0 or type(row.get("run_number")) is not int:
            continue
        if not 0<row["run_number"]<number:continue
        eligible.append(row)
    return max(eligible,key=lambda r:r["run_number"],default=None)

def write_selection(path):
    if os.environ.get("GITHUB_REPOSITORY")!=REPO:raise ValueError("Unexpected repository")
    doc=json.loads(Path(path).read_text(encoding="utf8"))
    current=os.environ["SELFQA_TARGET_SHA"]
    if not re.fullmatch(r"[0-9a-f]{40}",current):raise ValueError("Invalid target")
    ancestors=subprocess.check_output(["git","rev-list","--max-count=8",current],text=True).splitlines()[1:]
    row=select_run(doc.get("workflow_runs"),ancestors,int(os.environ["GITHUB_RUN_NUMBER"]))
    if row:
        with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf8") as out:
            for field in ("id","head_sha","run_number"):
                out.write(("run_id" if field=="id" else field)+"="+str(row[field])+"\n")
    print("PERSONA_PREVIOUS "+json.dumps({"selected_run_id":row["id"] if row else None,
        "recent_ancestor_found":bool(row)}))

def _bank():
    from qa.rotating_knowledge_qa import pool
    rows=pool()
    if len(rows)>MAX_ENTRIES:raise ValueError("Review progress capacity for expanded bank")
    return {r["case_id"]:r for r in rows}

def _matches(row,case):
    return (row.get("case_id")==case["case_id"] and row.get("question")==case["question"]
            and row.get("role")==case["role"] and row.get("domain")==case["domain"]
            and row.get("entity_id")=="adm:"+str(case["province_code"]) and case["scope"]=="PROVINCE")

def retained_references(case,status,row):
    """Rebuild review-only tasks from bounded, allowlisted reference pointers.
    A retained pointer is not a fetched document, verified claim or approval.
    """
    from qa.persona_reference_handoff import build_reference_tasks
    if not isinstance(row,dict):return {},[]
    read=row.get("read")
    if not isinstance(read,dict) or read.get("disambiguation"):return {},[]
    structured=row.get("structured_reference")
    if not isinstance(structured,dict):structured={}
    tasks=build_reference_tasks({"case_id":case["case_id"],"question":case["question"],
        "entity_id":"adm:"+str(case["province_code"]),"domain":case["domain"],"status":status,
        "read":read,"structured_reference":structured})
    if not tasks:return {},[]
    receipt={"read":{"revision":read["revision"],"authority_reference_urls":[]}}
    for task in tasks:
        for origin in task["origins"]:
            field=("structured_reference" if origin["origin"]=="WIKIDATA_STATEMENT_REFERENCE"
                   else "read")
            record=receipt.setdefault(field,{"revision":origin["revision"],"authority_reference_urls":[]})
            if task["source_url"] not in record["authority_reference_urls"]:
                record["authority_reference_urls"].append(task["source_url"])
    return receipt,tasks

def entry(case,run,rid,retest,passed,status,reference_row=None):
    status=str(status)[:90]
    receipt,tasks=retained_references(case,status,reference_row)
    return {"case_id":case["case_id"],"entity_id":"adm:"+str(case["province_code"]),
            "question":case["question"],"role":case["role"],"domain":case["domain"],
            "last_research_run_number":run,"research_run_id":rid,"last_retest_run_number":retest,
            "contract_pass":passed,"research_status":status,"publication_authorized":False,
            "reference_receipt":receipt,"reference_task_ids":[t["review_task_id"] for t in tasks]}

def previous_entries(doc,bank,expected_sha,expected_number,expected_id):
    if (doc.get("target_sha")!=expected_sha or doc.get("run_number")!=expected_number
            or doc.get("policy")!="BOUNDED_LIVE_REFERENCE_RESEARCH_ONLY"
            or doc.get("production_writes")!=0 or doc.get("published_claims")!=0):
        raise ValueError("Previous research receipt mismatch")
    out={}
    # Migrate current-run pointers from older artifacts that only retained
    # attempt counters. Never infer missing older references from counters.
    recent={}
    cases=doc.get("cases",[])
    for row in cases if isinstance(cases,list) else []:
        if not isinstance(row,dict) or row.get("network_attempted") is not True:continue
        cid=row.get("case_id")
        if not isinstance(cid,str):continue
        case=bank.get(cid)
        if case and _matches(row,case):recent[cid]=row
    progress=doc.get("progress")
    if progress is not None:
        if not isinstance(progress,dict) or progress.get("policy")!="RESEARCH_PROGRESS_ONLY":
            raise ValueError("Invalid progress receipt")
        rows=progress.get("entries")
        if not isinstance(rows,list) or len(rows)>MAX_ENTRIES:raise ValueError("Invalid progress size")
        for row in rows:
            if not isinstance(row,dict):raise ValueError("Invalid progress entry")
            cid=row.get("case_id");case=bank.get(cid)
            if not case or not _matches(row,case):continue
            run=row.get("last_research_run_number");rid=row.get("research_run_id")
            retest=row.get("last_retest_run_number")
            if (type(run) is not int or not 0<run<=expected_number or type(rid) is not int or rid<=0
                    or type(retest) is not int or not run<=retest<=expected_number or cid in out):
                raise ValueError("Invalid progress lineage")
            receipt=row.get("reference_receipt")
            if not receipt and run==expected_number and rid==expected_id:
                receipt=recent.get(cid)
            out[cid]=entry(case,run,rid,retest,row.get("contract_pass") is True,
                           row.get("research_status","HOLD"),receipt)
    elif not doc.get("stopped_for_provider"):
        # Bootstrap the actual older six-case receipt, not assumed successes.
        for row in doc.get("cases",[]):
            if not isinstance(row,dict):continue
            case=bank.get(row.get("case_id"))
            if not case or not _matches(row,case):continue
            out[case["case_id"]]=entry(case,expected_number,expected_id,expected_number,
                                       False,row.get("status","HOLD"),row)
    return out

def load_previous(report):
    sha=os.environ.get("HDVIA_PERSONA_PREVIOUS_SHA","")
    number=os.environ.get("HDVIA_PERSONA_PREVIOUS_NUMBER","")
    rid=os.environ.get("HDVIA_PERSONA_PREVIOUS_ID","")
    if not (sha or number or rid):return {}
    if (not re.fullmatch(r"[0-9a-f]{40}",sha) or not number.isdecimal() or not rid.isdecimal()
            or not 0<int(number)<report["run_number"] or int(rid)<=0):
        raise ValueError("Invalid previous selection")
    if not PREVIOUS.is_file() or PREVIOUS.stat().st_size>8_000_000:
        raise ValueError("Previous artifact unavailable or too large")
    return previous_entries(json.loads(PREVIOUS.read_text(encoding="utf8")),_bank(),sha,int(number),int(rid))

def advance(report,previous,result):
    from conversation_engine import ConversationIntelligenceEngine
    from self_qa_loop import evaluate_case
    from selfqa_feedback_loop import offline
    bank=_bank()
    entries={k:dict(v) for k,v in previous.items()}
    number=report["run_number"];run_id=int(os.environ["GITHUB_RUN_ID"])
    comparisons={r["case_id"]:r for r in result["review_loop"]["reanswers"]}
    for row in result["cases"]:
        if row.get("network_attempted") is not True:continue
        case=bank[row["case_id"]]
        if not _matches(row,case):raise ValueError("Current case provenance mismatch")
        cid=case["case_id"]
        entries[cid]=entry(case,number,run_id,number,comparisons.get(cid,{}).get("after_pass") is True,
                           row["status"],row)
    # Retest old cases in age order without repeating provider requests.
    due=sorted(previous.values(),key=lambda r:(r["last_retest_run_number"],r["case_id"]))[:MAX_RETEST]
    retested=improved=regressed=errors=0
    with offline():
        engine=ConversationIntelligenceEngine()
        for old in due:
            cid=old["case_id"];case=bank[cid]
            try:
                answer=engine.answer(case["question"],allow_inline_research=False)
                ok=evaluate_case(case["question"],case["domain"],answer)["ok"] is True
                improved+=int(ok and not old["contract_pass"])
                regressed+=int(not ok and old["contract_pass"])
                entries[cid]["contract_pass"]=ok
                entries[cid]["last_retest_run_number"]=number
                retested+=1
            except Exception:
                errors+=1
    return {"policy":"RESEARCH_PROGRESS_ONLY","previous_entries":len(previous),
            "total_entries":len(entries),"new_research_attempts":len(set(entries)-set(previous)),
            "pending_contract":sum(not r["contract_pass"] for r in entries.values()),
            "retained_reference_tasks":sum(len(r.get("reference_task_ids",[])) for r in entries.values()),
            "cases_with_retained_reference_tasks":sum(bool(r.get("reference_task_ids")) for r in entries.values()),
            "prior_cases_retested":retested,"prior_cases_improved":improved,
            "prior_cases_regressed":regressed,"retest_errors":errors,
            "external_calls_for_prior_retests":0,"publication_authorized":False,
            "entries":sorted(entries.values(),key=lambda r:r["case_id"])}

if __name__=="__main__":
    if len(sys.argv)!=3 or sys.argv[1]!="select-run":raise SystemExit("select-run <file>")
    write_selection(sys.argv[2])
