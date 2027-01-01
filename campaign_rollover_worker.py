"""Existing GitHub Actions runner: bounded sequential native campaign worker.
Checkpoint is an immutable artifact; every microbatch updates a local atomic
checkpoint. A later runner resumes the last uploaded checkpoint, never resets
an expired/uncertain chain. No actions:write or production database writes.
"""
import json, gzip, math, os, subprocess, sys, time, io, zipfile, urllib.request, urllib.parse
from pathlib import Path
from campaign_rollover import (CONTRACT, PAGE, TARGET, PROGRAM, valid_plan, valid_step)
from online_training_campaign import valid_receipt, MAX_CASES
from online_adaptive_review import SHA, HEX64
from production_version_gate import verify
from workflow_resilience import call_json
from qa.adaptive_training import TEMPLATES, digest
from capacity_control import make_plan, valid_snapshot
from operational_cycle import (campaign_observations, development_batch, emit,
                               resume_checkpoint)
from development_review_queue import (prepare_review, validate_review, start_recheck,
                                      prepare_recheck, validate_recheck, recheck_summary)

ROOT=Path(__file__).resolve().parent
STATE_PATH=ROOT/"data/system/workflow_state/campaign-rollover-state.json.gz"
RECEIPTS_PATH=ROOT/"data/system/workflow_state/campaign-rollover-receipts.json"
CAPACITY_PATH=ROOT/"data/system/workflow_state/capacity-plan.json"
CAPACITY_NAME="hdvia-capacity-plan"
CHECKPOINT_NAME="hdvia-training-rollover-state"
LEGACY_NAME="hdvia-training-campaign"
REPO="thanhhaitk01/hdvia"
OLD_SHA="a3164cd05296981b7f580246e57f3252a32f004c"
ANCHOR_RUN=52723152710
CAP_BYTES=96*1024*1024
MAX_WIRE=64*1024*1024
MAX_STEPS=24
BUDGET=200
SCHEMA=1

# The catalogue drops punctuation and orders both spellings by level.
# Use the same bit numbering as campaign_rollover.descriptor.
_BIT_LEVELS=tuple(2 if level==1 and plain else level
                  for _,_,level in TEMPLATES for plain in (False,True))


def level_end(level,claims):
    return claims*sum(value<=level for value in _BIT_LEVELS)


def resume_round(s,plan):
    """Restore the exact calibration prefix, or start a fresh unlocked sweep.

    Called once per admitted runner, after cooldown, capacity and plan checks.
    Only the calibration and its development queue are per sweep. Exact masks,
    bootstrap identities and cohort progress span every round and release.
    """
    n=plan["eligible_claims"]
    if plan["pool_size"]!=level_end(4,n):
        raise ValueError("incomplete campaign catalogue")
    scope=plan["sha"],plan["snapshot_sha256"]
    if (s["scope_sha"],s["snapshot"])!=scope:
        start_recheck(s)
        s.update(scope_sha=scope[0],snapshot=scope[1],cursor=0,quality={},
                 level_cap=2,batch=4,calibration_round=1)
        s.pop("development_review",None)
        return
    end=level_end(s["level_cap"],n)
    if s["cursor"]>end:
        raise ValueError("checkpoint outside unlocked levels")
    s.setdefault("calibration_round",1)
    if s["cursor"]==end:
        validate_complete(s,n)
        # Keep the previous round's results in its immutable artifact. Never
        # pool votes, cherry-pick successful retries or train on acceptance.
        start_recheck(s)
        s.update(cursor=0,quality={},calibration_round=s["calibration_round"]+1)
        s.pop("development_review",None)


def validate_complete(s,claims):
    """Never discard an unfinished or inconsistent calibration at a boundary."""
    baseline=None
    for i in range(1,s["level_cap"]+1):
        groups=s["quality"].get(str(i))
        if not groups:
            raise ValueError("missing level in completed round")
        split=tuple(set(groups[key]["families"]) for key in ("development","acceptance"))
        if (not split[0].isdisjoint(split[1]) or sum(map(len,split))!=claims
            or (baseline is not None and split!=baseline)):
            raise ValueError("incomplete or inconsistent round")
        baseline=split


def promote_complete(s,claims):
    """A good prefix cannot certify a level with unseen families."""
    if s["cursor"]!=level_end(s["level_cap"],claims):
        return False
    validate_complete(s,claims)
    return promote(s)


def empty_state():
    return {"schema":SCHEMA,"program":PROGRAM,"contract":CONTRACT,"masks":{},"legacy":[],
            "total":0,"stage":1,"stage_progress":0,"scope_sha":None,"snapshot":None,"cursor":0,
            "level_cap":2,"quality":{},"batch":4,"hold_until":0,"status":"BOOTSTRAP",
            "last_run":0,"bootstrap_receipts":[]}

def normalize_stage(s,target=TARGET):
    s["stage"]=s["total"]//target+1
    s["stage_progress"]=s["total"]%target

def load_seed(s,r):
    # Previous read-only receipt has externally validated case hashes. Import once.
    if not valid_receipt({"ok":True,**r},r["sha"],MAX_CASES):
        raise ValueError("invalid historical receipt")
    if r["receipt_id"] in s["bootstrap_receipts"]:
        return
    known=set(s["legacy"])
    for c in r["cases"]:
        if c["countable"]:
            known.add(c["case_id"])
    s["legacy"]=sorted(known)
    s["total"]=len(known)+sum(v.bit_count() for v in s["masks"].values())
    s["bootstrap_receipts"].append(r["receipt_id"])
    normalize_stage(s)

def validate_state(s, *, target=TARGET):
    if (not isinstance(s,dict) or s.get("schema")!=SCHEMA or s.get("program")!=PROGRAM
        or s.get("contract")!=CONTRACT or not isinstance(s.get("masks"),dict)
        or not isinstance(s.get("legacy"),list) or len(s["legacy"])!=len(set(s["legacy"]))
        or any(not HEX64.fullmatch(k) or type(v) is not int or not 0<v<1<<24 for k,v in s["masks"].items())
        or any(not HEX64.fullmatch(k) for k in s["legacy"])
        or s.get("total")!=sum(v.bit_count() for v in s["masks"].values())+len(s["legacy"])
        or s.get("stage")!=s["total"]//target+1 or s.get("stage_progress")!=s["total"]%target
        or type(s.get("calibration_round",1)) is not int or s.get("calibration_round",1)<1
        or type(s.get("cursor")) is not int or s["cursor"]<0
        or type(s.get("batch")) is not int or not 1<=s["batch"]<=MAX_CASES
        or type(s.get("level_cap")) is not int or not 2<=s["level_cap"]<=4
        or type(s.get("last_run")) is not int or s["last_run"]<0
        or type(s.get("hold_until")) not in (int,float) or not math.isfinite(s["hold_until"])
        or not isinstance(s.get("quality"),dict)
        or not isinstance(s.get("bootstrap_receipts"),list)
        or any(not HEX64.fullmatch(x) for x in s["bootstrap_receipts"])):
        raise ValueError("invalid checkpoint")
    if (s["scope_sha"] is None)!=(s["snapshot"] is None):
        raise ValueError("inconsistent checkpoint scope")
    if s["scope_sha"] is not None and (not SHA.fullmatch(s["scope_sha"]) or not HEX64.fullmatch(s["snapshot"])):
        raise ValueError("invalid checkpoint scope")
    for level,groups in s["quality"].items():
        if level not in {"1","2","3","4"} or set(groups)!={"development","acceptance"}:
            raise ValueError("invalid quality")
        for q in groups.values():
            if (set(q)!={"families","pass"} or not isinstance(q["families"],dict)
                or any(not HEX64.fullmatch(f) or v is not True for f,v in q["families"].items())
                or type(q["pass"]) is not int or not 0<=q["pass"]<=len(q["families"])):
                raise ValueError("invalid quality")
    validate_review(s)
    validate_recheck(s)
    return s

def migrate_legacy(s,c):
    if c["case_id"] not in s["legacy"]:
        return
    bit=1<<c["bit"];f=c["family"]
    if s["masks"].get(f,0)&bit:
        raise ValueError("checkpoint contains conflicting legacy duplicate")
    s["legacy"].remove(c["case_id"])
    s["masks"][f]=s["masks"].get(f,0)|bit

def seen(s,c):
    return bool(s["masks"].get(c["family"],0)&(1<<c["bit"])) or c["case_id"] in s["legacy"]

def record(s,c,*,target=TARGET):
    migrate_legacy(s,c)
    if seen(s,c):
        return False
    s["masks"][c["family"]]=s["masks"].get(c["family"],0)|(1<<c["bit"])
    s["total"]+=1
    normalize_stage(s,target)
    return True

def qgroup(s,c):
    return s["quality"].setdefault(str(c["level"]),{k:{"families":{},"pass":0} for k in ("development","acceptance")})[c["split"]]

def quality_needed(s,c):
    return c["family"] not in qgroup(s,c)["families"]

def lower_bound(p,n):
    if n==0:return 0
    z=1.96;ph=p/n
    return (ph+z*z/(2*n)-z*math.sqrt((ph*(1-ph)+z*z/(4*n))/n))/(1+z*z/n)

def promote(s):
    level=s["level_cap"]
    groups=s["quality"].get(str(level),{})
    if level<4 and set(groups)=={"development","acceptance"} and all(
        len(g["families"])>=30 and lower_bound(g["pass"],len(g["families"]))>=.8 for g in groups.values()):
        s["level_cap"]+=1
        return True
    return False

def save(s,receipts,*,confirm=False):
    validate_state(s)
    raw=json.dumps(s,separators=(",",":"),sort_keys=True).encode()
    if len(raw)>CAP_BYTES:
        raise ValueError("checkpoint capacity hold")
    zipped=gzip.compress(raw,compresslevel=5,mtime=0)
    if len(zipped)>MAX_WIRE:
        raise ValueError("checkpoint storage hold")
    STATE_PATH.parent.mkdir(parents=True,exist_ok=True)
    # Durable on the runner before upload. Old uploaded state remains valid on interruption.
    for path,content in ((STATE_PATH,zipped),(RECEIPTS_PATH,json.dumps(receipts,separators=(",",":")).encode())):
        tmp=path.with_suffix(path.suffix+".tmp")
        tmp.write_bytes(content);tmp.replace(path)
        if confirm and path.read_bytes()!=content:
            raise ValueError("runner checkpoint read-back mismatch")

def gh(path,binary=False):
    # Existing job token, scoped actions:read. gh follows GitHub's signed archive redirect.
    result=subprocess.run(["gh","api",path],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          check=True,timeout=30)
    if len(result.stdout)>MAX_WIRE:
        raise ValueError("artifact response too large")
    return result.stdout if binary else json.loads(result.stdout)

def artifacts(name):
    data=gh(f"repos/{REPO}/actions/artifacts?name={name}&per_page=100")
    return sorted((a for a in data["artifacts"] if a["name"]==name),
                  key=lambda a:a.get("workflow_run",{}).get("id",0),reverse=True)

def trusted_artifact(a,run_id,*,name):
    wr=a.get("workflow_run") or {}
    if (a.get("name")!=name or a.get("expired") is not False or type(a.get("id")) is not int
        or type(a.get("size_in_bytes")) is not int or not 0<a["size_in_bytes"]<=MAX_WIRE
        or wr.get("head_branch")!="main" or not SHA.fullmatch(wr.get("head_sha",""))
        or type(wr.get("id")) is not int or not ANCHOR_RUN<=wr["id"]<run_id
        or wr.get("repository_id")!=1467246052 or wr.get("head_repository_id")!=1467246052):
        raise ValueError("untrusted checkpoint metadata")
    r=gh(f"repos/{REPO}/actions/runs/{wr['id']}")
    if (r.get("head_sha")!=wr["head_sha"] or r.get("head_branch")!="main"
        or r.get("path","").split("@")[0]!=".github/workflows/hdvia-self-update.yml"
        or r.get("run_attempt")!=1 or r.get("status")!="completed"):
        raise ValueError("untrusted checkpoint workflow")
    return wr

def read_archive(a,filename):
    raw=gh(f"repos/{REPO}/actions/artifacts/{a['id']}/zip",binary=True)
    # GitHub records the ZIP digest; bind content to the metadata where available.
    import hashlib
    if a.get("digest") and a["digest"]!="sha256:"+hashlib.sha256(raw).hexdigest():
        raise ValueError("artifact digest mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        match=[x for x in z.infolist() if x.filename.rsplit("/",1)[-1]==filename and not x.is_dir()]
        if len(match)!=1 or match[0].file_size>MAX_WIRE:
            raise ValueError("missing or excessive checkpoint")
        return z.read(match[0])

def AnyWorkerStarted(job):
    return any(step.get("name")=="Run resumable adaptive campaign worker" and step.get("status") in ("in_progress","completed")
               and step.get("conclusion")!="skipped" for step in job.get("steps",[]))

def restore(run_id):
    previous=artifacts(CHECKPOINT_NAME)
    if previous:
        a=previous[0]
        wr=trusted_artifact(a,run_id,name=CHECKPOINT_NAME)
        packed=read_archive(a,STATE_PATH.name)
        with gzip.GzipFile(fileobj=io.BytesIO(packed)) as gz:
            raw=gz.read(CAP_BYTES+1)
        if len(raw)>CAP_BYTES:
            raise ValueError("checkpoint too large")
        s=validate_state(json.loads(raw))
        if s["last_run"]!=wr["id"]:
            raise ValueError("checkpoint run mismatch")
        return s
    # Missing chain must NOT be confused with first initialization. A prior
    # post-anchor campaign on newer code without a checkpoint requires review.
    listing=gh(f"repos/{REPO}/actions/workflows/hdvia-self-update.yml/runs?branch=main&per_page=100")
    for r in listing["workflow_runs"]:
        if not ANCHOR_RUN<r["id"]<run_id or r["head_sha"]==OLD_SHA:
            continue
        jobs=gh(f"repos/{REPO}/actions/runs/{r['id']}/jobs?per_page=100")["jobs"]
        if any(j.get("name")=="campaign" and AnyWorkerStarted(j) for j in jobs):
            raise ValueError("prior rollover job has no retained checkpoint")
    s=empty_state()
    seed=json.loads((ROOT/"data/hdvia_campaign_bootstrap.json").read_text())
    if seed["sha"]!=OLD_SHA or seed["receipt_id"]!="ca6b361b14c0c8a09a37ad44e0143541e476d2687c85f8896a8c9368202bb493":
        raise ValueError("bootstrap provenance mismatch")
    load_seed(s,seed)
    # Include every available prior V1 receipt on the known previous deployment.
    for a in artifacts(LEGACY_NAME):
        wr=a.get("workflow_run") or {}
        if wr.get("head_sha")!=OLD_SHA or not ANCHOR_RUN<wr.get("id",0)<run_id:
            continue
        trusted_artifact(a,run_id,name=LEGACY_NAME)
        d=json.loads(read_archive(a,"campaign-review.json"))
        remote=d.get("remote",{})
        if remote.get("ok") is True:
            load_seed(s,remote["receipt"])
    return validate_state(s)

def token():
    url=os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"]
    url+=("&" if "?" in url else "?")+urllib.parse.urlencode({"audience":"hdvia-self-update"})
    req=urllib.request.Request(url,headers={"Authorization":"Bearer "+os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]})
    with urllib.request.urlopen(req,timeout=10) as r:
        value=json.load(r)["value"]
    if not value: raise ValueError("missing OIDC token")
    return value

def main():
    sha=os.environ["GITHUB_SHA"]; run_id=int(os.environ["GITHUB_RUN_ID"])
    if not SHA.fullmatch(sha) or os.getenv("GITHUB_REF")!="refs/heads/main" or os.getenv("GITHUB_REPOSITORY")!=REPO:
        raise ValueError("invalid runner identity")
    expected=os.getenv("HDVIA_CONTINUATION_SHA","")
    parent=os.getenv("HDVIA_CONTINUATION_PARENT","")
    if expected and expected!=sha:
        raise ValueError("stale continuation release")
    if parent and (not parent.isdecimal() or not expected or not 0<int(parent)<run_id):
        raise ValueError("invalid continuation parent")
    if run_id<=0 or os.getenv("GITHUB_RUN_ATTEMPT","1")!="1":
        raise ValueError("invalid campaign attempt")
    s,retried=resume_checkpoint(restore,run_id)
    previous_run=s["last_run"]
    if parent and s["last_run"]!=int(parent):
        raise ValueError("stale continuation checkpoint")
    waiting=s["scope_sha"]==sha and s["hold_until"]>time.time()
    receipts=[]
    start=time.monotonic()
    round_complete=False
    def checkpoint(status,active_budget):
        save(s,receipts,confirm=True)
        emit(sha,run_id,"campaign",campaign_observations(
            s,sha,previous_run,retried,active_budget,len(receipts),status))
    def finish(status,cooldown=0):
        # When the last step is slow, both backoffs apply. Keep the pressure
        # signal for other lanes without shortening the exhaustion cooldown.
        if round_complete:
            cooldown=max(cooldown,3600)
        active_budget=budget
        if status in ("HOLD_BACKPRESSURE","HOLD_RECONCILE_REMOTE_OR_VERSION"):
            reduced=make_plan(None,sha,run_id,elapsed=time.monotonic()-start)
            CAPACITY_PATH.write_text(json.dumps(reduced,separators=(",",":")))
            print(json.dumps({"capacity_plan_final":reduced}),flush=True)
            active_budget=reduced
        s["status"]=status;s["hold_until"]=time.time()+cooldown
        checkpoint(status,active_budget)
        print(json.dumps({"status":status,"sha":sha,"stage":s["stage"],"stage_progress":s["stage_progress"],
                          "total_distinct":s["total"],"calibration_round":s.get("calibration_round",1),"level_cap":s["level_cap"],"next_batch":s["batch"],
                          "receipts":len(receipts),"new_countable":sum(r["new_countable"] for r in receipts),
                          "paired_development_recheck":recheck_summary(s),
                          "evaluated":sum(r["receipt"]["evaluated"] for r in receipts)}))
    def remote(body,validator):
        verify(sha,require_learning=True)
        result=call_json("https://hdvia.vn",token(),"/api/v1/self-update/run",
                         {**body,"expected_sha":sha},timeout=30,retries=0,validate=validator)
        if not result["ok"]:
            raise RuntimeError("remote hold")
        verify(sha,require_learning=True)
        return result["response"]
    probe_start=time.monotonic()
    try:
        sample=remote({"mode":"capacity_snapshot"},lambda p:valid_snapshot(p,sha))
    except Exception:
        sample=None
    if waiting and s["status"] in ("HOLD_BACKPRESSURE","HOLD_RECONCILE_REMOTE_OR_VERSION","HOLD_CAPACITY_PROBE"):
        sample=None
    budget=make_plan(sample,sha,run_id,elapsed=time.monotonic()-probe_start)
    CAPACITY_PATH.parent.mkdir(parents=True,exist_ok=True)
    CAPACITY_PATH.write_text(json.dumps(budget,separators=(",",":")))
    print(json.dumps({"capacity_plan":budget}),flush=True)
    # The checkpoint chain must advance even during a watchdog wait.
    s["last_run"]=run_id
    if waiting:
        checkpoint("WATCHDOG_WAIT",budget)
        print(json.dumps({"status":"WATCHDOG_WAIT","stage":s["stage"],
                          "stage_progress":s["stage_progress"],"total_distinct":s["total"],
                          "reason":s["status"]}))
        return
    if budget["pressure"]=="HOLD":
        finish("HOLD_CAPACITY_PROBE",1800);return
    max_steps=min(MAX_STEPS,budget["caps"]["training_steps"])
    max_batch=budget["caps"]["training_batch"]
    try:
        # Every run validates current snapshot; a new exact release/snapshot restarts
        # coverage order and calibration, while cumulative distinct progress survives.
        first=remote({"mode":"campaign_plan","limit":PAGE,"cursor":0},
                     lambda p:valid_plan(p,sha,0))
        snapshot=first["snapshot_sha256"]
        resume_round(s,first)
        save(s,receipts)
        pages=0;steps=0;p=None
        while time.monotonic()-start<BUDGET and steps<max_steps and pages<max_steps:
            cursor=s["cursor"]
            if cursor>=first["pool_size"]:
                finish("HOLD_WAITING_FOR_NEW_APPROVED_CASES",3600);return
            if p is None or not p["cursor"]<=cursor<p["next_cursor"]:
                p=first if cursor==0 else remote({"mode":"campaign_plan","limit":PAGE,"cursor":cursor},
                    lambda p:valid_plan(p,sha,cursor) and p["snapshot_sha256"]==snapshot
                             and p["pool_size"]==first["pool_size"]
                             and p["eligible_claims"]==first["eligible_claims"])
                pages+=1
            # Reserve one slot for an independent fixed-catalog diagnostic.
            # Never increase the live-answer budget or mix its grade with campaign votes.
            probe=max_batch>=8 and s["batch"]>=8 and steps%3==2
            # Preserve the fixed diagnostic cadence even when slowing the
            # campaign after a regression in paired development controls.
            batch_limit=development_batch(s,min(max_batch,s["batch"]))-int(probe)
            wanted=[];positions=[];qflag=None;level=None;families=set()
            for pos in range(cursor,p["next_cursor"]):
                c=p["cases"][pos-p["cursor"]]
                if (_BIT_LEVELS[c["bit"]]!=c["level"] or not
                    level_end(c["level"]-1,first["eligible_claims"])<=pos<level_end(c["level"],first["eligible_claims"])):
                    raise ValueError("case outside catalogue level")
                if c["level"]>s["level_cap"]:
                    if wanted:break
                    finish("HOLD_QUALITY_GATE_OR_NEW_EVIDENCE",3600);return
                migrate_legacy(s,c)
                q=quality_needed(s,c)
                # The cursor, not lifetime coverage, owns evaluation order.
                # All variants run once per sweep; only the first family
                # observation per level is eligible for the Wilson gate.
                if wanted and (c["level"]!=level or q!=qflag or (q and c["family"] in families)):
                    break
                qflag=q;level=c["level"];families.add(c["family"])
                wanted.append(c);positions.append(pos)
                if len(wanted)>=batch_limit:break
            if not wanted:
                save(s,receipts);continue
            ids=[c["case_id"] for c in wanted]
            t=time.monotonic()
            r=remote({"mode":"campaign_step","limit":len(ids),"snapshot":snapshot,"case_ids":ids,
                      **({"fixed_probe":True} if probe else {})},
                     lambda p:valid_step(p,sha,snapshot,ids))
            latency=time.monotonic()-t;steps+=1
            if "fixed_qa" in r:
                if not probe:
                    raise ValueError("unrequested fixed QA diagnostic")
                print(json.dumps({"fixed_qa":r.pop("fixed_qa"),"sha":sha,"snapshot":snapshot}),flush=True)
            if (r["pool_size"]!=first["pool_size"] or r["eligible_claims"]!=first["eligible_claims"]
                or any(not c["countable"] for c in r["cases"][:-1])):
                raise ValueError("receipt is not a contiguous catalogue prefix")
            review=prepare_review(s,wanted,r)
            comparison=prepare_recheck(s,wanted,r)
            new=0;stage_before=s["stage"]
            for i,case in enumerate(r["cases"]):
                c=wanted[i]
                if not case["countable"]:
                    s["cursor"]=positions[i]
                    break
                new+=record(s,c)
                s["cursor"]=positions[i]+1
                if qflag:qgroup(s,c)["families"][c["family"]]=True
            s["development_review"]=review
            s.update(comparison)
            if qflag:
                for split,g in r["by_split"].items():
                    s["quality"][str(level)][split]["pass"]+=g.get("PASS",0)
            promoted=promote_complete(s,first["eligible_claims"])
            round_complete=s["cursor"]==level_end(s["level_cap"],first["eligible_claims"])
            if latency<4 and not r["totals"].get("ERROR",0) and r["evaluated"]==len(ids):
                s["batch"]=min(max_batch,s["batch"]+2)
            elif latency>7 or r["evaluated"]<len(ids):
                s["batch"]=max(1,s["batch"]//2)
            envelope={"ok":True,"status":"SUCCESS","http_status":200,"receipt":{k:v for k,v in r.items() if k!="ok"},
                      "new_countable":new,"stage_before":stage_before,"stage_after":s["stage"],
                      "quality_promoted":promoted,"calibration_round":s["calibration_round"],"latency_seconds":round(latency,3)}
            receipts.append(envelope)
            save(s,receipts)
            # Same receipt shape as the original campaign: coordinator can archive every run.
            print(json.dumps(envelope,separators=(",",":")),flush=True)
            if r["totals"].get("ERROR",0) or latency>12:
                s["batch"]=max(1,s["batch"]//2)
                finish("HOLD_BACKPRESSURE",1800);return
            if round_complete:
                # End even when the final step consumed the runner budget.
                # The watchdog starts a fresh round after normal exhaustion
                # backoff, even if neither code nor evidence has changed.
                verify(sha,require_learning=True)
                status=("HOLD_WAITING_FOR_NEW_APPROVED_CASES" if s["cursor"]==first["pool_size"]
                        else "HOLD_QUALITY_GATE_OR_NEW_EVIDENCE")
                finish(status,3600)
                return
            time.sleep(1.0)
        verify(sha,require_learning=True)
        finish("RESUME_NEXT_WATCHDOG")
    except Exception:
        s["batch"]=max(1,s["batch"]//2)
        # No blind retry on timeout, 429, changed snapshot or invalid response.
        finish("HOLD_RECONCILE_REMOTE_OR_VERSION",1800)

if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        sha=os.getenv("GITHUB_SHA","")
        run=os.getenv("GITHUB_RUN_ID","")
        if SHA.fullmatch(sha) and run.isdecimal() and int(run)>0:
            emit(sha,int(run),"campaign",{
                pid:{"status":"HOLD_CHECKPOINT_OR_RUNNER"} for pid in ("21","23","24","26","27","28")})
        print(json.dumps({"status":"HOLD_CHECKPOINT_OR_RUNNER","error_type":type(exc).__name__}))
        sys.exit(1)
