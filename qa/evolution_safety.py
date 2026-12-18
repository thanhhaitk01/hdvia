"""Unprivileged QA contracts for processes 27/28.

No IO, model calls, subprocess, source writes, dispatch, deploy or authority.
Run only from an independently reviewed trusted revision. Proposed code is
untrusted text; AST analysis is triage, not a sandbox or security proof.
"""
import ast
import hashlib
from io import StringIO
import json
import re

POLICY_VERSION="evolution-qa-v1"
# Fixed, small candidate scope; control plane, tests, auth, workflows and
# publication policies are outside scope. Expanding this list needs review.
ROUTE_PATHS={
    "RETRIEVAL_RUNTIME_REPAIR": ("adaptive_research_engine.py",),
    "ANSWER_EXECUTION_REPAIR": ("conversation_engine.py",),
    "ANSWER_CONTRACT_AND_SYNTHESIS_REVIEW": ("conversation_engine.py",),
}
MAX_SOURCE_BYTES=65536
MAX_AST_NODES=15000
MAX_ATTEMPTS=3
FLAGS={"execution_authorized":False,"source_write_authorized":False,
       "secret_access_authorized":False,"publication_authorized":False,
       "production_write":False,"release_authorized":False}

def require(ok,message):
    if not ok:
        raise ValueError(message)

def sha(value):
    return isinstance(value,str) and re.fullmatch(r"[a-f0-9]{40}",value) is not None

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,
        separators=(",",":"),allow_nan=False).encode()).hexdigest()

def proposal_request(base_sha,task_id,route):
    require(sha(base_sha),"Invalid base revision")
    require(isinstance(task_id,str) and re.fullmatch(r"evolution:[a-f0-9]{64}",task_id),"Invalid task identity")
    require(isinstance(route,str) and route in ROUTE_PATHS,"Invalid proposal route")
    record={"policy":POLICY_VERSION,"base_sha":base_sha,"task_id":task_id,
        "route":route,"allowed_paths":list(ROUTE_PATHS[route]),
        "max_files":1,"state":"REQUEST_INDEPENDENT_PROPOSAL_REVIEW",**FLAGS}
    return {**record,"request_id":digest(record)}

def static_review(request,path,before,after):
    """Inspect a single proposed Python replacement; never execute or write."""
    require(isinstance(request,dict) and request==proposal_request(
        request.get("base_sha"),request.get("task_id"),request.get("route")),"Invalid request")
    require(isinstance(path,str) and path in request["allowed_paths"],"Path outside reviewed scope")
    require(all(isinstance(s,str) and 0<len(s)<=MAX_SOURCE_BYTES and
                len(s.encode("utf-8"))<=MAX_SOURCE_BYTES for s in (before,after)),"Source size limit")
    require(before!=after,"Empty change")
    def analyze(source):
        try:
            nodes=list(ast.walk(ast.parse(source,filename=path)))
        except (SyntaxError,RecursionError,ValueError) as exc:
            raise ValueError("Invalid Python syntax") from exc
        require(len(nodes)<=MAX_AST_NODES,"AST size limit")
        imports=set()
        sensitive=set()
        for node in nodes:
            if isinstance(node,ast.Import):
                imports.update(a.name for a in node.names)
            if isinstance(node,ast.ImportFrom):
                imports.add(("."*node.level)+(node.module or ""))
            if isinstance(node,ast.Call):
                name=node.func.id if isinstance(node.func,ast.Name) else (
                    node.func.attr if isinstance(node.func,ast.Attribute) else "")
                if name in {"eval","exec","compile","__import__","open","write","write_text",
                            "system","popen","run","Popen","connect","urlopen","getenv","chmod",
                            "unlink","rmtree","setattr","globals","locals"}:
                    sensitive.add(name)
        return imports,sensitive
    old_imports,old_sensitive=analyze(before)
    new_imports,new_sensitive=analyze(after)
    return {"policy":POLICY_VERSION,"request_id":request["request_id"],
            "base_sha":request["base_sha"],"path":path,
            "before_sha256":hashlib.sha256(before.encode()).hexdigest(),
            "after_sha256":hashlib.sha256(after.encode()).hexdigest(),
            "new_imports":sorted(new_imports-old_imports),
            "new_sensitive_call_names":sorted(new_sensitive-old_sensitive),
            "state":"HOLD_NEW_CAPABILITY_REVIEW" if new_imports-old_imports or new_sensitive-old_sensitive
                    else "STATIC_REVIEW_ONLY_INDEPENDENT_TEST_REQUIRED",
            "security_verified":False,**FLAGS}

def recovery_key(request):
    """Identity of an exact review receipt; no retry permission."""
    require(isinstance(request,dict) and sha(request.get("target_sha")),"Invalid recovery revision")
    fields={"task_id":r"r:[a-f0-9]{20}","completion_id":r"rc:[a-f0-9]{24}",
            "record_id":r"rcr:[a-f0-9]{24}","receipt_sha256":r"[a-f0-9]{64}"}
    require(all(isinstance(request.get(k),str) and re.fullmatch(p,request[k])
                for k,p in fields.items()),"Invalid recovery identity")
    require(request.get("request_kind") in ("PLAN_ALTERNATE_SOURCE_DISCOVERY",
        "PLAN_SCOPED_EVIDENCE_VERIFICATION","RECONCILE_REFERENCE_BEFORE_RETRY"),"Invalid recovery action")
    require(request.get("state")=="HOLD_TRUSTED_EXECUTOR_REVIEW" and
        type(request.get("max_tasks")) is int and request["max_tasks"]==1 and
        all(request.get(k) is False for k in ("execution_authorized","source_read_authorized",
            "publication_authorized","quality_gap_closed")),"Unsafe recovery request")
    return digest([POLICY_VERSION,request["target_sha"],*[request[k] for k in fields],
                   request["request_kind"]])

def retry_review(request,prior,now,*,stopped=True):
    """Advisory circuit breaker using exact, caller-supplied prior receipts.
    A trusted executor must re-read durable state and acquire its own lease.
    Times are integer Unix seconds; no sleeping or implicit scheduling.
    """
    key=recovery_key(request)
    require(request.get("recovery_key")==key,"Recovery digest mismatch")
    require(type(now) is int and now>=0,"Invalid clock")
    require(isinstance(prior,list) and len(prior)<=MAX_ATTEMPTS,"Invalid prior attempts")
    last=-1
    for index,row in enumerate(prior,1):
        require(isinstance(row,dict) and row.get("recovery_key")==key and
            type(row.get("attempt")) is int and row["attempt"]==index and
            row.get("outcome") in ("SOURCE_UNAVAILABLE","NO_EVIDENCE","RECEIPT_READY") and
            type(row.get("finished_at")) is int and last<=row["finished_at"]<=now and
            row["finished_at"]>=0,"Invalid attempt receipt")
        require(index==len(prior) or row["outcome"]!="RECEIPT_READY","Retry after ready receipt")
        last=row["finished_at"]
    wait_until=last+min(3600,300*2**max(0,len(prior)-1)) if prior else now
    if stopped is not False: state="HOLD_STOPPED"
    elif prior and prior[-1]["outcome"]=="RECEIPT_READY": state="HOLD_INDEPENDENT_RECEIPT_REVIEW"
    elif len(prior)>=MAX_ATTEMPTS: state="HOLD_RETRY_BUDGET_EXHAUSTED"
    elif now<wait_until: state="HOLD_COOLDOWN"
    else: state="RETRY_PROPOSAL_REVIEW_REQUIRED"
    return {"policy":POLICY_VERSION,"recovery_key":key,"state":state,
        "attempts_recorded":len(prior),"max_attempts":MAX_ATTEMPTS,
        "not_before":wait_until,"source_read_authorized":False,**FLAGS}


def compare_quality_receipts(base_sha,candidate_sha,baseline,candidate,*,expected_suite_sha256):
    """Compare exact case outcomes from independently collected QA artifacts.

    The caller must obtain both reports and the pinned suite digest from a
    trusted QA runner, not the patch author. This function never verifies
    runner identity, security, provenance, or authorization by itself.
    No scalar score can conceal an individual regression.
    """
    require(sha(base_sha) and sha(candidate_sha) and base_sha!=candidate_sha,
            "Invalid comparison revisions")
    require(isinstance(expected_suite_sha256,str) and
            re.fullmatch(r"[a-f0-9]{64}",expected_suite_sha256),"Invalid pinned suite")
    def inventory(report,target):
        require(isinstance(report,dict) and report.get("target_sha")==target and
                type(report.get("questions_evaluated")) is int and report["questions_evaluated"]==300,
                "Invalid exact QA report")
        rows=report.get("quality_checks")
        require(isinstance(rows,list) and len(rows)==300,"Incomplete suite")
        result={}
        for row in rows:
            require(isinstance(row,dict) and type(row.get("ok")) is bool,"Invalid outcome")
            fields=[row.get("entity_name"),row.get("domain"),row.get("query")]
            require(all(isinstance(v,str) and 0<len(v)<=50000 for v in fields),"Invalid case identity")
            key=digest(fields)
            require(key not in result,"Duplicate case")
            result[key]=row["ok"]
        require(type(report.get("passed")) is int and report["passed"]==sum(result.values()),
                "Inconsistent QA score")
        require(digest(sorted(result))==expected_suite_sha256,"Changed QA suite")
        return result
    old=inventory(baseline,base_sha)
    new=inventory(candidate,candidate_sha)
    require(old.keys()==new.keys(),"Different case inventories")
    improved=sorted(k for k in old if not old[k] and new[k])
    regressed=sorted(k for k in old if old[k] and not new[k])
    state=("HOLD_REGRESSION" if regressed else
           "IMPROVEMENT_REVIEW_REQUIRED" if improved else "HOLD_NO_MEASURED_IMPROVEMENT")
    return {"policy":POLICY_VERSION,"state":state,"base_sha":base_sha,"candidate_sha":candidate_sha,
        "suite_sha256":expected_suite_sha256,"baseline_report_sha256":digest(baseline),
        "candidate_report_sha256":digest(candidate),"baseline_passed":sum(old.values()),
        "candidate_passed":sum(new.values()),"improved_case_ids":improved,
        "regressed_case_ids":regressed,"independent_runner_verified":False,
        "security_verified":False,"formal_acceptance":False,"quality_gaps_closed":0,**FLAGS}



MAX_QUALITY_ROUNDS=8


def review_quality_history(base_sha, reports, *, expected_suite_sha256):
    """Replay a bounded sequence of exact QA reports without changing state.

    The caller supplies ordered, independently collected artifacts. A commit
    digest identifies a revision, not its ancestry or the runner's identity.
    Replaying the same history is deterministic. Never approve a patch,
    promote a score, persist a task or treat a later recovery as an erasure
    of an earlier regression.
    """
    require(sha(base_sha) and isinstance(reports,list)
            and 2<=len(reports)<=MAX_QUALITY_ROUNDS,"Invalid quality history")
    revisions=[r.get("target_sha") if isinstance(r,dict) else None for r in reports]
    require(all(sha(s) for s in revisions) and revisions[0]==base_sha
            and len(set(revisions))==len(revisions),"Invalid or repeated revision")
    rounds=[]
    improved_ever=set()
    regressed_ever=set()
    open_regressions=set()
    for i in range(1,len(reports)):
        step=compare_quality_receipts(revisions[i-1],revisions[i],reports[i-1],
                                      reports[i],expected_suite_sha256=expected_suite_sha256)
        improved=set(step["improved_case_ids"])
        regressed=set(step["regressed_case_ids"])
        recovered=improved & open_regressions
        newly_improved=improved-regressed_ever-improved_ever
        recurring=regressed & regressed_ever
        open_regressions.difference_update(improved)
        open_regressions.update(regressed)
        improved_ever.update(improved)
        regressed_ever.update(regressed)
        rounds.append({"round":i,"base_sha":revisions[i-1],"candidate_sha":revisions[i],
            "baseline_report_sha256":step["baseline_report_sha256"],
            "candidate_report_sha256":step["candidate_report_sha256"],
            "baseline_passed":step["baseline_passed"],"candidate_passed":step["candidate_passed"],
            "state":step["state"],"newly_improved_case_ids":sorted(newly_improved),
            "regressed_case_ids":sorted(regressed),"recovered_case_ids":sorted(recovered),
            "recurring_regression_case_ids":sorted(recurring)})
    net=compare_quality_receipts(base_sha,revisions[-1],reports[0],reports[-1],
                                 expected_suite_sha256=expected_suite_sha256)
    state=("HOLD_REGRESSION" if open_regressions else
           "HOLD_PRIOR_REGRESSION_REVIEW" if regressed_ever else
           "IMPROVEMENT_REVIEW_REQUIRED" if net["improved_case_ids"] else
           "HOLD_NO_MEASURED_IMPROVEMENT")
    history_id=digest([POLICY_VERSION,expected_suite_sha256,revisions,
                       rounds[0]["baseline_report_sha256"],
                       *[r["candidate_report_sha256"] for r in rounds]])
    return {"policy":"EXACT_QUALITY_HISTORY_V1","history_id":history_id,
            "state":state,"base_sha":base_sha,"current_sha":revisions[-1],
            "suite_sha256":expected_suite_sha256,"rounds":rounds,
            "baseline_passed":net["baseline_passed"],"current_passed":net["candidate_passed"],
            "net_improved_case_ids":net["improved_case_ids"],
            "net_regressed_case_ids":net["regressed_case_ids"],
            "historical_regression_case_ids":sorted(regressed_ever),
            "open_regression_case_ids":sorted(open_regressions),
            "independent_runner_verified":False,"ancestry_verified":False,
            "persisted":False,"formal_acceptance":False,"quality_gaps_closed":0,
            "integration_authorized":False,"data_acquisition_authorized":False,
            "score_delta_authorized":False,**FLAGS}


# Whole-file replacement retains its original 64 KiB cap. This separate
# contract accepts only one bounded function replacement in a digest-pinned
# trusted baseline. Context limits are not proposal allowances.
MAX_TRUSTED_CONTEXT_BYTES=512*1024
MAX_CONTEXT_AST_NODES=100000
PATCH_POLICY="evolution-scoped-patch-v1"


def _parse_context(source,path):
    try:
        tree=ast.parse(source,filename=path)
        require(sum(1 for _ in ast.walk(tree))<=MAX_CONTEXT_AST_NODES,"Context AST size limit")
        return tree
    except (SyntaxError,RecursionError,ValueError) as exc:
        raise ValueError("Invalid or oversized Python context") from exc


def _target_function(tree,target):
    require(isinstance(target,str) and re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*(?:\.[A-Za-z_][A-Za-z_0-9]*)?",target),
            "Invalid function target")
    parts=target.split(".")
    parent=tree
    if len(parts)==2:
        owners=[node for node in tree.body if isinstance(node,ast.ClassDef) and node.name==parts[0]]
        require(len(owners)==1,"Ambiguous or missing class target")
        parent=owners[0]
    matches=[(i,node) for i,node in enumerate(parent.body)
             if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name==parts[-1]]
    require(len(matches)==1,"Ambiguous or missing function target")
    index,node=matches[0]
    require(not node.decorator_list,"Decorated function requires independent review")
    return parent,index,node


def _function_signature(node):
    return (type(node).__name__,node.name,ast.dump(node.args),
            ast.dump(node.returns) if node.returns else None,
            node.type_comment, tuple(ast.dump(p) for p in getattr(node,"type_params",[])))


def _sensitive_counts(node):
    from collections import Counter
    names={"eval","exec","compile","__import__","open","write","write_text",
           "system","popen","run","Popen","connect","urlopen","getenv","chmod",
           "unlink","rmtree","setattr","globals","locals"}
    return Counter(n.func.id if isinstance(n.func,ast.Name) else n.func.attr
                   for n in ast.walk(node) if isinstance(n,ast.Call)
                   and isinstance(n.func,(ast.Name,ast.Attribute))
                   and (n.func.id if isinstance(n.func,ast.Name) else n.func.attr) in names)


def _scope_candidate(request,path,baseline,patch,*,expected_base_sha256):
    import textwrap
    require(isinstance(request,dict) and request==proposal_request(
        request.get("base_sha"),request.get("task_id"),request.get("route")),"Invalid request")
    require(isinstance(path,str) and path in request["allowed_paths"],"Path outside reviewed scope")
    require(isinstance(baseline,str) and 0<len(baseline)<=MAX_TRUSTED_CONTEXT_BYTES
            and len(baseline.encode())<=MAX_TRUSTED_CONTEXT_BYTES and "\r" not in baseline,
            "Trusted context size or line ending")
    base_digest=hashlib.sha256(baseline.encode()).hexdigest()
    require(isinstance(expected_base_sha256,str) and base_digest==expected_base_sha256,
            "Trusted baseline digest mismatch")
    require(isinstance(patch,dict) and set(patch)=={"target","before_sha256","replacement"},
            "Invalid scoped patch schema")
    replacement=patch["replacement"]
    require(isinstance(replacement,str) and 0<len(replacement)<=MAX_SOURCE_BYTES
            and len(replacement.encode())<=MAX_SOURCE_BYTES and replacement.endswith("\n")
            and "\r" not in replacement and "\x00" not in replacement,"Patch size or line ending")
    tree=_parse_context(baseline,path)
    parent,index,old=_target_function(tree,patch["target"])
    lines=list(StringIO(baseline))
    start,end=old.lineno-1,old.end_lineno
    old_text="".join(lines[start:end])
    require(len(old_text.encode())<=MAX_SOURCE_BYTES and old_text.endswith("\n"),"Old scope size or line ending")
    require(hashlib.sha256(old_text.encode()).hexdigest()==patch["before_sha256"],"Stale function digest")
    require(sum(1 for _ in ast.walk(old))<=MAX_AST_NODES,"Old scope AST size limit")
    new_tree=_parse_context(replacement,path)
    require(len(new_tree.body)==1 and isinstance(new_tree.body[0],(ast.FunctionDef,ast.AsyncFunctionDef)),
            "Patch must contain exactly one function")
    new=new_tree.body[0]
    require(not new.decorator_list and _function_signature(old)==_function_signature(new),
            "Function signature or decorator changed")
    require(sum(1 for _ in ast.walk(new))<=MAX_AST_NODES,"Patch AST size limit")
    require(ast.dump(old)!=ast.dump(new),"Empty semantic change")
    old_dedented=textwrap.dedent(old_text)
    narrow=static_review(request,path,old_dedented,replacement)
    indent=" " * old.col_offset
    require(old_text.startswith(indent+"def ") or old_text.startswith(indent+"async def "),
            "Unsupported function indentation")
    rendered=textwrap.indent(replacement,indent)
    require(len(rendered.encode())<=MAX_SOURCE_BYTES,"Rendered patch size limit")
    candidate="".join(lines[:start])+rendered+"".join(lines[end:])
    require(len(candidate.encode())<=MAX_TRUSTED_CONTEXT_BYTES,"Candidate context size limit")
    changed_tree=_parse_context(candidate,path)
    new_parent,new_index,new_node=_target_function(changed_tree,patch["target"])
    require(index==new_index and ast.dump(new_node)==ast.dump(new),"Changed target scope")
    # Verify the complete module's parsed structure outside the exact scope,
    # in addition to constructing the candidate from unchanged prefix/suffix.
    parent.body[index]=ast.Pass()
    new_parent.body[new_index]=ast.Pass()
    require(ast.dump(tree)==ast.dump(changed_tree),"Change escaped function scope")
    extra_calls=sorted((_sensitive_counts(new)-_sensitive_counts(old)).keys())
    report={**narrow,"patch_policy":PATCH_POLICY,"target":patch["target"],
            "base_sha256":base_digest,"candidate_sha256":hashlib.sha256(candidate.encode()).hexdigest(),
            "scope_before_sha256":patch["before_sha256"],
            "replacement_sha256":hashlib.sha256(replacement.encode()).hexdigest(),
            "new_sensitive_call_names":sorted(set(narrow["new_sensitive_call_names"])|set(extra_calls)),
            "scope_before_bytes":len(old_text.encode()),"scope_after_bytes":len(rendered.encode()),
            "context_bytes":len(baseline.encode()),"security_verified":False,**FLAGS}
    if report["new_sensitive_call_names"] or report["new_imports"]:
        report["state"]="HOLD_NEW_CAPABILITY_REVIEW"
    report["patch_review_id"]=digest(report)
    return report,candidate


def scoped_patch_review(request,path,baseline,patch,*,expected_base_sha256):
    """Review one proposed function replacement against a trusted digest.

    The caller must obtain the baseline and digest independently from the
    exact requested revision. This pure function does not attest Git ancestry,
    authorize execution, write a candidate, or replace the old static gate.
    """
    report,_=_scope_candidate(request,path,baseline,patch,
                              expected_base_sha256=expected_base_sha256)
    return report
