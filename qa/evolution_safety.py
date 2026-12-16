"""Unprivileged QA contracts for processes 27/28.

No IO, model calls, subprocess, source writes, dispatch, deploy or authority.
Run only from an independently reviewed trusted revision. Proposed code is
untrusted text; AST analysis is triage, not a sandbox or security proof.
"""
import ast
import hashlib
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
