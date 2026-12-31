"""Resumable national campaign protocol. Only approved, fixed case identities.
No production state writes, user questions, provider calls or publication authority.
"""
from collections import Counter, deque
from time import monotonic
from qa.adaptive_training import VERSION, TEMPLATES, digest, grade
from online_adaptive_review import eligible_rows, hold, SHA, HEX64, MAX_CASES
from online_training_campaign import (make_pool, receipt_id, valid_receipt, PROGRAM,
                                      TARGET, STATUS, PROVINCES, current_slot)
CONTRACT = digest([VERSION, TEMPLATES, ["accented", "unaccented"]])
PAGE = 128

def catalogue(approved_rows, sha):
    rows = eligible_rows(approved_rows)
    if not rows:
        return None
    manifest, geo, groups, coverage, hosts = make_pool(rows, sha)
    levels = {}
    for split, cells in groups.items():
        for province, cases in cells.items():
            for case in cases:
                levels.setdefault(case.level, {}).setdefault((province, split, case.domain), deque()).append(case)
    result = []
    for level, cells in sorted(levels.items()):
        # Round robin province, split and domain; no giant unmapped bucket can starve others.
        active=deque(sorted(cells))
        while active:
            k=active.popleft()
            result.append(cells[k].popleft())
            if cells[k]:
                active.append(k)
    return manifest, geo, result, coverage, hosts

def descriptor(case, manifest, geo):
    row = manifest.rows[case.claim_id]
    bit = next(i for i,t in enumerate(TEMPLATES) if t[0] == case.template)*2 + int(case.spelling=="unaccented")
    return {"case_id":case.case_id,"family":digest([CONTRACT,case.claim_id,case.revision,row["question"]]),
            "bit":bit,"level":case.level,"split":case.split,"province_code":geo[case.claim_id]}

def ready(sha, expected_sha, enabled):
    return isinstance(sha,str) and SHA.fullmatch(sha) and sha==expected_sha and enabled()

def plan(*,sha,expected_sha,approved_rows,enabled,cursor,limit=PAGE):
    if not ready(sha,expected_sha,enabled):
        return hold("HOLD_VERSION_OR_DISABLED")
    if type(cursor) is not int or cursor<0 or type(limit) is not int or not 1<=limit<=PAGE:
        return hold("HOLD_INVALID_CURSOR")
    data=catalogue(approved_rows,sha)
    if not data:
        return hold("HOLD_NO_APPROVED_CASES")
    m,geo,cases,coverage,hosts=data
    if cursor>len(cases):
        return hold("HOLD_INVALID_CURSOR")
    if not enabled():
        return hold("HOLD_DISABLED")
    items=[descriptor(c,m,geo) for c in cases[cursor:cursor+limit]]
    p={"ok":True,"status":"LIVE_CAMPAIGN_PLAN","program":PROGRAM,"sha":sha,
       "snapshot_sha256":m.identity["snapshot_sha256"],"contract":CONTRACT,"cursor":cursor,
       "next_cursor":cursor+len(items),"pool_size":len(cases),"eligible_claims":len(m.rows),
       "source_host_count":hosts,"province_codes_with_claims":coverage,"cases":items}
    p["plan_id"]=digest([p[k] for k in ("program","sha","snapshot_sha256","contract","cursor","next_cursor","pool_size","eligible_claims","source_host_count","province_codes_with_claims","cases")])
    return p

def valid_plan(p,sha,cursor):
    try:
        if (p["ok"] is not True or p["status"]!="LIVE_CAMPAIGN_PLAN" or p["program"]!=PROGRAM
            or p["sha"]!=sha or p["contract"]!=CONTRACT or not HEX64.fullmatch(p["snapshot_sha256"])
            or p["cursor"]!=cursor or not type(p["pool_size"]) is int or p["pool_size"]<1
            or type(p["eligible_claims"]) is not int or p["eligible_claims"]<1
            or not 0<p["pool_size"]<=24*p["eligible_claims"]
            or type(p["source_host_count"]) is not int or p["source_host_count"]<1
            or not set(p["province_codes_with_claims"])<=PROVINCES
            or len(p["cases"])>PAGE or p["next_cursor"]!=cursor+len(p["cases"])
            or not 0<=cursor<=p["next_cursor"]<=p["pool_size"]
            or (not p["cases"] and cursor!=p["pool_size"])):
            return False
        seen=set(); family_bits=set()
        for c in p["cases"]:
            if (set(c)!={"case_id","family","bit","level","split","province_code"}
                or not HEX64.fullmatch(c["case_id"]) or not HEX64.fullmatch(c["family"])
                or type(c["bit"]) is not int or not 0<=c["bit"]<24
                or type(c["level"]) is not int or not 1<=c["level"]<=4
                or c["split"] not in ("development","acceptance")
                or c["province_code"] not in PROVINCES|{"UNMAPPED"}
                or c["case_id"] in seen or (c["family"],c["bit"]) in family_bits):
                return False
            seen.add(c["case_id"]);family_bits.add((c["family"],c["bit"]))
        return p["plan_id"]==digest([p[k] for k in ("program","sha","snapshot_sha256","contract","cursor","next_cursor","pool_size","eligible_claims","source_host_count","province_codes_with_claims","cases")])
    except (TypeError,KeyError,ValueError,AttributeError):
        return False

def step(*,sha,expected_sha,approved_rows,enabled,answer,snapshot,case_ids,max_seconds=8,fixed_probe=False):
    if not ready(sha,expected_sha,enabled):
        return hold("HOLD_VERSION_OR_DISABLED")
    if (type(fixed_probe) is not bool or not isinstance(case_ids,list)
        or not 1<=len(case_ids)<=MAX_CASES-int(fixed_probe)
        or any(not isinstance(c,str) or not HEX64.fullmatch(c) for c in case_ids)
        or len(set(case_ids))!=len(case_ids)
        or not isinstance(snapshot,str) or not HEX64.fullmatch(snapshot)):
        return hold("HOLD_INVALID_CASES")
    start=monotonic()
    data=catalogue(approved_rows,sha)
    if not data:
        return hold("HOLD_NO_APPROVED_CASES")
    m,geo,cases,coverage,hosts=data
    if m.identity["snapshot_sha256"]!=snapshot:
        return hold("HOLD_SNAPSHOT_CHANGED")
    lookup={c.case_id:c for c in cases}
    if not set(case_ids)<=lookup.keys():
        return hold("HOLD_CASE_NOT_APPROVED")
    counts={"development":Counter(),"acceptance":Counter()}
    completed=[]
    for cid in case_ids:
        if not enabled():
            return hold("HOLD_DISABLED")
        if monotonic()-start>=max_seconds:
            break
        case=lookup[cid]
        try:
            state=grade(answer(case.prompt),m.rows[case.claim_id])
        except Exception:
            state="ERROR"
        counts[case.split][state]+=1
        completed.append({"case_id":cid,"split":case.split,"province_code":geo[case.claim_id],
                          "domain":case.domain,"canonical":case.template=="bare" and case.spelling=="accented",
                          "countable":state!="ERROR","development_result":state if case.split=="development" else None})
        if state=="ERROR":
            break
    if not enabled():
        return hold("HOLD_DISABLED")
    if not completed:
        return hold("HOLD_BUDGET")
    p={"ok":True,"status":STATUS,"program":PROGRAM,"target":TARGET,"sha":sha,"slot":current_slot(),
       "snapshot_sha256":snapshot,"pool_size":len(cases),"eligible_claims":len(m.rows),"source_host_count":hosts,
       "province_codes_with_claims":coverage,"province_codes_missing":sorted(PROVINCES-set(coverage)),
       "cases":completed,"evaluated":len(completed),"totals":dict(counts["development"]+counts["acceptance"]),
       "by_split":{k:dict(v) for k,v in counts.items()},"release_authorized":False,"publication_authorized":False,
       "model_weights_updated":False,"next_stage_authorized":False}
    p["receipt_id"]=receipt_id(p)
    if fixed_probe and len(completed)==len(case_ids) and not p["totals"].get("ERROR"):
        # One reserved slot only. Leave 1s margin on the existing time budget.
        from fixed_ledger_probe import probe
        p["fixed_qa"]=probe(answer=answer,seed=case_ids[0],
                            admitted=lambda: enabled() and monotonic()-start < max_seconds-1)
        if not enabled():
            return hold("HOLD_DISABLED")
    return p

def valid_step(p,sha,snapshot,case_ids):
    from fixed_ledger_probe import valid_summary
    return (valid_receipt(p,sha,len(case_ids)) and p["snapshot_sha256"]==snapshot
            and ("fixed_qa" not in p or (len(case_ids)<MAX_CASES and valid_summary(p["fixed_qa"])))
            and [c["case_id"] for c in p["cases"]]==case_ids[:p["evaluated"]])
