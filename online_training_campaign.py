"""Production campaign: bounded, read-only evaluation of real approved claims.
A receipt is an observation, not a new fact, a model update, or release approval.
The coordinator deduplicates hashed case IDs across revisions of the deployment.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import zip_longest
from time import monotonic
from urllib.parse import urlsplit
from online_adaptive_review import eligible_rows, hold, SHA, HEX64, MAX_CASES
from qa.adaptive_training import Manifest, STATES, digest, grade
from province_data import CURRENT_BY_CODE, resolve_province
from knowledge_claims import claim_source_urls
from knowledge_recognition import build_index

PROGRAM = "HDVIA-NATIONAL-1000000-V1"
TARGET = 1_000_000
STATUS = "LIVE_CAMPAIGN_REVIEW_COMPLETE"
PROVINCES = frozenset(CURRENT_BY_CODE)

def current_slot():
    return int(datetime.now(timezone.utc).timestamp() // 3600)

def geography(rows):
    # Match exact IDs only. build_index returns (alias index, first-token index);
    # False selects the accent-preserving map *inside* the alias index.
    claims = {row["knowledge_id"]: row["entity_id"] for row in rows}
    requested = set(claims.values())
    by_id = defaultdict(set)
    index, _ = build_index()
    for aliases in index[False].values():
        for eid, entry in aliases.items():
            if eid not in requested:
                continue
            codes = by_id[eid]
            if (entry.get("is_geographic") is False or
                    entry.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
                codes.add(None)
                continue
            # Keep disagreement and invalid declarations as blockers, including
            # when two aliases point at inconsistent metadata for the same ID.
            for field in ("province_code", "admin_code"):
                code = entry.get(field)
                if code is not None and code != "":
                    codes.add(str(code) if str(code) in PROVINCES else None)
            for field in ("province", "admin_unit"):
                if entry.get(field):
                    province = resolve_province(entry[field])
                    codes.add(str(province["code"]) if province else None)
    result = {}
    for claim_id, eid in claims.items():
        codes = by_id[eid]
        if eid.startswith("adm:") and eid[4:] in PROVINCES:
            codes.add(eid[4:])
        result[claim_id] = next(iter(codes)) if len(codes) == 1 and None not in codes else "UNMAPPED"
    return result

def make_pool(rows, sha):
    manifest = Manifest(rows, sha)
    geo = geography(rows)
    groups = defaultdict(lambda: defaultdict(list))
    for case in manifest.cases():
        # Punctuation-only changes are not independent campaign cases.
        if case.spelling == "punctuation":
            continue
        groups[case.split][geo[case.claim_id]].append(case)
    ordered = {split:{code:sorted(cases,key=lambda c:(c.template!="bare",c.template,c.spelling,c.entity_id,c.claim_id))
                         for code,cases in groups[split].items()}
               for split in ("development","acceptance")}
    hosts = set()
    for row in rows:
        for url in claim_source_urls(row):
            host = urlsplit(url).hostname
            if host:
                hosts.add(host.lower().removeprefix("www."))
    coverage = sorted(set(geo.values()) & PROVINCES)
    return manifest, geo, ordered, coverage, len(hosts)

def receipt_id(payload):
    return digest([payload[k] for k in ("program","sha","slot","snapshot_sha256",
                    "pool_size","eligible_claims","source_host_count","province_codes_with_claims",
                    "province_codes_missing","cases","totals","by_split")])

def review(*, sha, expected_sha, approved_rows, answer, enabled, slot,
           limit=MAX_CASES, max_seconds=8):
    if not isinstance(sha,str) or not SHA.fullmatch(sha) or expected_sha != sha:
        return hold("HOLD_VERSION_MISMATCH")
    if type(limit) is not int or not 1 <= limit <= MAX_CASES or type(slot) is not int or slot < 1:
        return hold("HOLD_INVALID_LIMIT")
    if not enabled():
        return hold("HOLD_DISABLED")
    started = monotonic()
    rows = eligible_rows(approved_rows)
    if not rows:
        return hold("HOLD_NO_APPROVED_CASES")
    manifest, geo, groups, coverage, source_count = make_pool(rows, sha)
    cases = []
    for split, budget in (("development",limit-limit//3),("acceptance",limit//3)):
        cells = groups[split]
        codes = sorted(cells)
        if not codes or not budget:
            continue
        # Every tick rotates geographic buckets; even a very large unmapped
        # bucket cannot starve known provinces. Within each bucket rotate cases.
        offset = slot*budget
        for i in range(min(budget,sum(map(len,cells.values())))):
            pos=offset+i
            code=codes[pos%len(codes)]
            cell=cells[code]
            case=cell[(pos//len(codes))%len(cell)]
            if case not in cases:
                cases.append(case)
    # Interleave acceptance, including when time budget permits only a partial receipt.
    dev = [c for c in cases if c.split == "development"]
    acc = [c for c in cases if c.split == "acceptance"]
    cases = [c for pair in zip_longest(dev,acc) for c in pair if c is not None]
    completed = []
    counts = {"development":Counter(),"acceptance":Counter()}
    for case in cases:
        if not enabled():
            return hold("HOLD_DISABLED")
        if monotonic()-started >= max_seconds:
            break
        row = manifest.rows[case.claim_id]
        try:
            state = grade(answer(case.prompt), row)
        except Exception:
            state = "ERROR"
        counts[case.split][state] += 1
        # No raw questions, answers, source URLs, entity IDs or claim IDs in receipts.
        completed.append({"case_id":case.case_id,"split":case.split,"province_code":geo[case.claim_id],
                          "domain":case.domain,"canonical":case.template=="bare" and case.spelling=="accented",
                          "countable":state!="ERROR","development_result":state if case.split=="development" else None})
        if state == "ERROR":
            break
    if not enabled():
        return hold("HOLD_DISABLED")
    if not completed:
        return hold("HOLD_BUDGET")
    totals = counts["development"] + counts["acceptance"]
    result = {"ok":True,"status":STATUS,"program":PROGRAM,"target":TARGET,"sha":sha,"slot":slot,
              "snapshot_sha256":manifest.identity["snapshot_sha256"],"pool_size":sum(len(cell) for cells in groups.values() for cell in cells.values()),
              "eligible_claims":len(rows),"source_host_count":source_count,
              "province_codes_with_claims":coverage,"province_codes_missing":sorted(PROVINCES-set(coverage)),
              "cases":completed,"evaluated":len(completed),"totals":dict(totals),
              "by_split":{k:dict(v) for k,v in counts.items()},
              "release_authorized":False,"publication_authorized":False,"model_weights_updated":False,
              "next_stage_authorized":False}
    result["receipt_id"] = receipt_id(result)
    return result

def valid_receipt(p, sha, limit):
    try:
        if (not isinstance(p,dict) or p.get("ok") is not True or p.get("status")!=STATUS
            or p.get("program")!=PROGRAM or p.get("target")!=TARGET or p.get("sha")!=sha
            or not SHA.fullmatch(sha) or not HEX64.fullmatch(p["snapshot_sha256"])
            or type(limit) is not int or not 1<=limit<=MAX_CASES
            or type(p["slot"]) is not int or p["slot"]<1
            or any(p.get(k) is not False for k in ("release_authorized","publication_authorized","model_weights_updated","next_stage_authorized"))
            or type(p["evaluated"]) is not int or not 1<=p["evaluated"]<=limit
            or len(p["cases"])!=p["evaluated"]
            or any(type(p[k]) is not int or p[k]<1 for k in ("pool_size","eligible_claims","source_host_count"))
            or p["pool_size"]<p["evaluated"] or p["pool_size"]>24*p["eligible_claims"]):
            return False
        present = p["province_codes_with_claims"]
        missing = p["province_codes_missing"]
        if present!=sorted(set(present)) or missing!=sorted(PROVINCES-set(present)) or not set(present)<=PROVINCES:
            return False
        seen=set()
        splits=Counter()
        dev_results=Counter()
        errors=Counter()
        for c in p["cases"]:
            if (set(c)!={"case_id","split","province_code","domain","canonical","countable","development_result"}
                or not HEX64.fullmatch(c["case_id"]) or c["case_id"] in seen
                or c["split"] not in ("development","acceptance")
                or c["province_code"] not in set(present)|{"UNMAPPED"}
                or not isinstance(c["domain"],str) or type(c["canonical"]) is not bool
                or type(c["countable"]) is not bool
                or (c["split"]=="development" and (c["development_result"] not in STATES
                    or c["countable"]!=(c["development_result"]!="ERROR")))
                or (c["split"]=="acceptance" and c["development_result"] is not None)):
                return False
            seen.add(c["case_id"]);splits[c["split"]]+=1
            if not c["countable"]:
                errors[c["split"]]+=1
            if c["split"]=="development":
                dev_results[c["development_result"]]+=1
        groups=p["by_split"]
        if set(groups)!={"development","acceptance"} or dict(dev_results)!=groups["development"]:
            return False
        for split, counts in groups.items():
            if not all(k in STATES and type(v) is int and 0<=v<=limit for k,v in counts.items()) or sum(counts.values())!=splits[split] or counts.get("ERROR",0)!=errors[split]:
                return False
        return (dict(Counter(groups["development"])+Counter(groups["acceptance"]))==p["totals"]
                and p["receipt_id"]==receipt_id(p))
    except (KeyError,TypeError,ValueError,AttributeError):
        return False
