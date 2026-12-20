"""Fixed secret-free QA rehearsal, NOT an arbitrary proposal executor.

The CLI reads one trusted Git revision and constructs fixed variants of the
alternative-route predicate and the research lineage parser. It runs only
extracted pure functions in a disposable Linux namespace. No repository,
credentials, database or network is mounted. Isolation is mandatory.
"""
import argparse
import ast
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess

from qa.evolution_safety import _scope_candidate, proposal_request, digest, FLAGS

PATH="conversation_engine.py"
TARGET="_route_alternative_requested"
RESEARCH_PATH="adaptive_research_engine.py"
RESEARCH_TARGET="adaptive_generation"
CASES=(
    ("existing_1","Có tuyến đường khác không?",True),
    ("existing_2","Tìm lộ trình thay thế",True),
    ("new_1","Xin lộ trình khác",True),
    ("new_2","Có hành trình thay thế không?",True),
    ("negative_1","Thuyết minh Hội An",False),
    ("negative_2","Tuyến đường Đà Nẵng",False),
    ("negative_3","Lịch sử tuyến đường",False),
    ("negative_4","Đường đi đến Hội An",False),
)
RESEARCH_CASES=(
    ("root",{},0),
    ("explicit",{"adaptive_generation":1},1),
    ("malformed",{"adaptive_generation":"1"},2),
    ("legacy_parent",{"parent_task_id":"qa:p","reason":"VALIDATION_CANDIDATE"},1),
    ("lowercase",{"parent_task_id":"qa:p","reason":"validation_candidate"},1),
    ("padded",{"parent_task_id":"qa:p","reason":" adaptive_research_depth "},1),
    ("no_parent",{"reason":"VALIDATION_CANDIDATE"},0),
    ("unrelated",{"parent_task_id":"qa:p","reason":"REVIEW"},0),
)


def _extract(source,name):
    tree=ast.parse(source)
    matches=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name]
    if len(matches)!=1 or matches[0].decorator_list:
        raise ValueError("Unexpected trusted helper")
    n=matches[0]
    return "".join(list(StringIO(source))[n.lineno-1:n.end_lineno])


def build_trials(source,base_sha):
    old=_extract(source,TARGET)
    if old.count('"lộ trình thay thế",')!=1 or old.count('"tuyến đường khác",')!=1:
        raise ValueError("Pinned review target changed; independent review required")
    variants=[("baseline",old),
              ("round1",old.replace('"lộ trình thay thế",','"lộ trình thay thế", "lộ trình khác",')),
              ("round2",old.replace('"lộ trình thay thế",','"lộ trình thay thế", "lộ trình khác", "hành trình thay thế",')),
              ("regression",old.replace('"lộ trình thay thế",','"lộ trình thay thế", "lộ trình khác", "hành trình thay thế",')
                               .replace('"tuyến đường khác",',''))]
    helpers="import re\n"+_extract(source,"_norm")+_extract(source,"_has_term")
    return _build_trials(source,base_sha,PATH,TARGET,"ANSWER_CONTRACT_AND_SYNTHESIS_REVIEW",
                         "fixed-qa-route-probe",old,variants,helpers)


def build_research_trials(source,base_sha):
    old=_extract(source,RESEARCH_TARGET)
    line='reason = str(task.get("followup_reason") or task.get("reason") or "")'
    parent_check='task.get("parent_task_id") and'
    limit="MAX_ADAPTIVE_GENERATION = 2\n"
    if old.count(line)!=1 or old.count(parent_check)!=1 or source.count(limit)!=1:
        raise ValueError("Pinned research target changed; independent review required")
    first=old.replace(line,line+".upper()")
    second=old.replace(line,line+".strip().upper()")
    variants=[("baseline",old),("round1",first),("round2",second),
              ("regression",second.replace(parent_check,"True and"))]
    return _build_trials(source,base_sha,RESEARCH_PATH,RESEARCH_TARGET,"RETRIEVAL_RUNTIME_REPAIR",
                         "fixed-qa-lineage-probe",old,variants,limit)


def _build_trials(source,base_sha,path,target,route,probe,old,variants,helpers):
    request=proposal_request(base_sha,"evolution:"+digest([probe,base_sha]),route)
    base_digest=hashlib.sha256(source.encode()).hexdigest()
    old_digest=hashlib.sha256(old.encode()).hexdigest()
    trials=[]
    for name,replacement in variants:
        if name=="baseline":
            review=None
            candidate=source
        else:
            review,candidate=_scope_candidate(request,path,source,
                {"target":target,"before_sha256":old_digest,
                 "replacement":replacement},expected_base_sha256=base_digest)
            if review["state"]!="STATIC_REVIEW_ONLY_INDEPENDENT_TEST_REQUIRED":
                raise ValueError("Trial patch held by review")
        trials.append({"name":name,"review":review,
                       "candidate_sha256":hashlib.sha256(candidate.encode()).hexdigest(),
                       "program":helpers+_extract(candidate,target)})
    return trials


def _run_isolated(program, *, cases=CASES, target=TARGET):
    # This private runner is called only by the fixed rehearsal above. It is
    # not a security boundary accepting unreviewed caller code.
    bwrap=shutil.which("bwrap",path="/usr/bin:/bin")
    unshare=shutil.which("unshare",path="/usr/bin:/bin")
    if not bwrap or not unshare or not Path("/usr/bin/python3").is_file():
        raise RuntimeError("HOLD_ISOLATION_UNAVAILABLE")
    prelude="""import resource, os, json
resource.setrlimit(resource.RLIMIT_CPU,(2,2))
resource.setrlimit(resource.RLIMIT_AS,(128*1024*1024,128*1024*1024))
resource.setrlimit(resource.RLIMIT_FSIZE,(1024*1024,1024*1024))
resource.setrlimit(resource.RLIMIT_NOFILE,(32,32))
resource.setrlimit(resource.RLIMIT_NPROC,(32,32))
resource.setrlimit(resource.RLIMIT_CORE,(0,0))
cap=next(line.split()[1] for line in open('/proc/self/status') if line.startswith('CapEff:'))
assert int(cap,16)==0
assert set(os.listdir('/')) <= {'usr','lib','lib64','proc','dev','tmp'}
assert not os.path.exists('/workspace') and not os.path.exists('/home')
network=os.readlink('/proc/self/ns/net')
pidns=os.readlink('/proc/self/ns/pid')
mountns=os.readlink('/proc/self/ns/mnt')
"""
    script=prelude+"\n"+program+"\n"+(
        "cases="+repr(cases)+"\n"+
        f"print(json.dumps({{'outcomes':{{name:{target}(value)==expected for name,value,expected in cases}},"
        "'net':network,'pid':pidns,'mnt':mountns,'cap_eff':cap}))\n")
    args=[unshare,"-Urn","--",bwrap,"--unshare-user","--unshare-pid","--unshare-ipc",
          "--unshare-uts","--disable-userns","--cap-drop","ALL","--die-with-parent",
          "--new-session","--clearenv","--ro-bind","/usr","/usr"]
    for lib in ("/lib","/lib64"):
        if Path(lib).exists():
            args.extend(["--ro-bind",lib,lib])
    args.extend(["--proc","/proc","--dev","/dev","--size","16777216","--tmpfs","/tmp",
                 "--chdir","/tmp","/usr/bin/python3","-I","-S","-"])
    try:
        result=subprocess.run(args,input=script,text=True,capture_output=True,timeout=10,
                              env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"},check=True)
        report=json.loads(result.stdout)
    except (OSError,subprocess.SubprocessError,ValueError) as exc:
        raise RuntimeError("HOLD_ISOLATION_OR_TRIAL_FAILED") from exc
    if (any(report.get(field)==os.readlink("/proc/self/ns/"+field)
            for field in ("net","pid","mnt")) or int(report["cap_eff"],16)!=0
            or set(report["outcomes"])!={r[0] for r in cases}
            or any(type(v) is not bool for v in report["outcomes"].values())):
        raise RuntimeError("HOLD_ISOLATION_OR_TRIAL_FAILED")
    return report["outcomes"]


def run_fixed_trial(root,exact_sha):
    root=Path(root).resolve()
    actual=subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()
    if actual!=exact_sha:
        raise ValueError("Exact trusted checkout required")
    route=_fixed_scope(root,actual,PATH,TARGET,CASES,build_trials)
    research=_fixed_scope(root,actual,RESEARCH_PATH,RESEARCH_TARGET,RESEARCH_CASES,build_research_trials)
    return {"state":"FIXED_ISOLATED_TRIAL_REVIEW_REQUIRED","base_sha":actual,
            "scopes":[route,research],"isolated_process_runs":10,
            "independent_runner_verified":False,"runtime_verified":False,
            "execution_authorized_for_arbitrary_proposals":False,
            "quality_gaps_closed":0,**FLAGS}


def _fixed_scope(root,sha,path,target,checks,build):
    source=subprocess.check_output(["git","show",f"{sha}:{path}"],cwd=root).decode()
    original=hashlib.sha256(source.encode()).hexdigest()
    if hashlib.sha256((root/path).read_bytes()).hexdigest()!=original:
        raise ValueError("Dirty reviewed source")
    trials=build(source,sha)
    rows=[]
    for trial in trials:
        outcomes=_run_isolated(trial["program"],cases=checks,target=target)
        rows.append({"name":trial["name"],"candidate_sha256":trial["candidate_sha256"],
                     "review":trial["review"],"outcomes":outcomes,"passed":sum(outcomes.values())})
    for old,new in zip(rows[:2],rows[1:3]):
        if not all(not value or new["outcomes"][key] for key,value in old["outcomes"].items()) or new["passed"]<=old["passed"]:
            raise RuntimeError("HOLD_NO_MEASURED_IMPROVEMENT")
    rejected=any(value and not rows[3]["outcomes"][key] for key,value in rows[2]["outcomes"].items())
    if not rejected:
        raise RuntimeError("HOLD_NEGATIVE_CONTROL_FAILED")
    # No candidate was ever installed. Re-run the preceding candidate to
    # prove discard/recovery, and confirm the trusted source is unchanged.
    recovered=_run_isolated(trials[2]["program"],cases=checks,target=target)==rows[2]["outcomes"]
    unchanged=hashlib.sha256((root/path).read_bytes()).hexdigest()==original
    if not recovered or not unchanged:
        raise RuntimeError("HOLD_RECOVERY_FAILED")
    return {"path":path,"target":target,"suite_sha256":digest(checks),
            "rows":rows,"regression_rejected":rejected,"prior_candidate_replayed":recovered,
            "tracked_source_unchanged":unchanged}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-sha",required=True)
    args=parser.parse_args()
    print(json.dumps(run_fixed_trial(Path(__file__).resolve().parents[1],args.base_sha),sort_keys=True))
