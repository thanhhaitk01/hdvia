"""Bounded, read-only adaptive review in the existing authenticated tick.

The isolated trainer owns long jobs. The live server receives no arbitrary
prompt or policy: evaluate a deterministic rotating slice of approved
stable claims, separate development from acceptance, and return review-only
retrieval gaps. No new scheduling owner, source permission, model training,
or production knowledge mutation.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import re
from time import monotonic
from qa.adaptive_training import Manifest, STATES, digest, grade
from knowledge_claims import has_public_evidence, validate_ledger_record
from learning_priority_engine import LearningPriorityEngine
from knowledge_recognition import normalize

MAX_CASES=12
DOMAINS=frozenset(("DESTINATION","HERITAGE","HERITAGE_INSCRIPTION","HISTORY","CULTURE",
                   "ARCHITECTURE","GEOGRAPHY","PEOPLE","RELIGION","FOOD","TOURISM"))
DYNAMIC=re.compile(r"\b(?:hom nay|ngay mai|gia ve|may gio|mo cua|dong cua|an toan|dat cho|"
                   r"thoi tiet|bao gia|chi duong|khoang cach|tuyen xe|lich trinh|canh bao)\b")
ID=re.compile(r"[A-Za-z0-9_.:/-]{1,160}")
HEX64=re.compile(r"[a-f0-9]{64}")
SHA=re.compile(r"[a-f0-9]{40}")
STATUS="LIVE_ADAPTIVE_REVIEW_COMPLETE"


def hold(reason):
    return {"ok":False,"status":reason,"evaluated":0,"release_authorized":False,
            "publication_authorized":False}


def current_slot():
    return datetime.now(timezone.utc).date().toordinal()


def eligible_rows(rows):
    selected=[]
    for row in rows:
        try:
            kid=validate_ledger_record(row)
            if row.get("domain") == "TOURISM":
                # Admit only independently reviewed, stable point-of-interest
                # descriptions. Live operations have a separate scenario suite.
                from curated_question_scope import valid_contract
                if row.get("topic_id") != "topic:36" or not valid_contract(row):
                    continue
            q=row.get("question")
            eid=row.get("entity_id")
            if (not ID.fullmatch(kid) or not isinstance(eid,str) or not ID.fullmatch(eid)
                    or not isinstance(q,str) or not 0<len(q)<=260 or "\n" in q or "\r" in q
                    or DYNAMIC.search(normalize(q,fold=True))
                    or row.get("domain") not in DOMAINS or type(row.get("revision")) is not int
                    or row.get("publication_authorized") is not True
                    or row.get("publication_status")!="APPROVED_FOR_PUBLICATION"
                    or not has_public_evidence(row)):
                continue
            selected.append(row)
        except (TypeError,ValueError,KeyError,AttributeError):
            continue
    # Ambiguous prompt or duplicate identity is not a valid independent case.
    questions=Counter(normalize(r["question"],fold=False) for r in selected)
    claims=Counter(r["knowledge_id"] for r in selected)
    return sorted((r for r in selected if claims[r["knowledge_id"]]==1
                   and questions[normalize(r["question"],fold=False)]==1),key=lambda r:r["knowledge_id"])


def select_cases(rows,slot,limit):
    if type(slot) is not int or slot<1 or type(limit) is not int or not 1<=limit<=MAX_CASES:
        raise ValueError("Invalid review budget")
    groups=defaultdict(lambda:defaultdict(list))
    for row in eligible_rows(rows):
        groups[Manifest.split(row["entity_id"])][row["entity_id"]].append(row)
    result=[]
    # Rotate independent entities per slot. Acceptance is never used to rank
    # or generate a review task, even when it reports a failure.
    for split,budget in (("development",limit-(limit//3)),("acceptance",limit//3)):
        if not budget:
            continue
        cells=groups[split]
        keys=sorted(cells)
        if not keys:
            continue
        offset=(slot*budget)%len(keys)
        for i in range(min(budget,len(keys))):
            options=cells[keys[(offset+i)%len(keys)]]
            result.append(options[(slot//max(1,len(keys)))%len(options)])
    return result


def review(*,sha,expected_sha,approved_rows,answer,enabled,slot,limit=MAX_CASES,max_seconds=8):
    if not isinstance(sha,str) or not SHA.fullmatch(sha) or expected_sha!=sha:
        return hold("HOLD_VERSION_MISMATCH")
    if type(limit) is not int or not 1<=limit<=MAX_CASES or type(slot) is not int or slot<1:
        return hold("HOLD_INVALID_LIMIT")
    if not enabled():
        return hold("HOLD_DISABLED")
    eligible=eligible_rows(approved_rows)
    cases=select_cases(eligible,slot,limit)
    if not cases:
        return hold("HOLD_NO_APPROVED_CASES")
    snapshot=digest([(r["knowledge_id"],r["revision"]) for r in eligible])
    counts={name:Counter() for name in ("development","acceptance")}
    work=[]
    started=monotonic()
    for row in cases:
        if not enabled():
            return hold("HOLD_DISABLED")
        if monotonic()-started>=max_seconds:
            return hold("HOLD_BUDGET")
        try:
            state=grade(answer(row["question"]),row)
        except Exception:
            state="ERROR"
        split=Manifest.split(row["entity_id"])
        counts[split][state]+=1
        if split=="development" and state!="PASS":
            work.append({"claim_id":row["knowledge_id"],"revision":row["revision"],
                         "entity_id":row["entity_id"],"domain":row["domain"],"result":state,
                         "gap_severity":0.5 if state=="PARTIAL" else 1.0,
                         "status":"REVIEW_EXISTING_RETRIEVAL","source_collection_authorized":False,
                         "publication_authorized":False})
    if not enabled():
        return hold("HOLD_DISABLED")
    totals=counts["development"]+counts["acceptance"]
    ranked=LearningPriorityEngine().rank_balanced(work)
    return {"ok":True,"status":STATUS,"sha":sha,"slot":slot,
            "snapshot_sha256":snapshot,"receipt_id":digest([sha,slot,snapshot,limit]),
            "evaluated":len(cases),"totals":dict(totals),
            "by_split":{key:dict(value) for key,value in counts.items()},
            "development_worklist":ranked,"publication_authorized":False,"release_authorized":False}


def valid_receipt(payload,sha,limit):
    if (not isinstance(payload,dict) or payload.get("ok") is not True or payload.get("status")!=STATUS
            or not isinstance(sha,str) or payload.get("sha")!=sha or not SHA.fullmatch(sha)
            or type(limit) is not int or not 1<=limit<=MAX_CASES
            or type(payload.get("slot")) is not int or payload["slot"]<1
            or not isinstance(payload.get("snapshot_sha256"),str)
            or not HEX64.fullmatch(payload["snapshot_sha256"])
            or payload.get("receipt_id")!=digest([sha,payload["slot"],payload["snapshot_sha256"],limit])
            or payload.get("release_authorized") is not False or payload.get("publication_authorized") is not False
            or type(payload.get("evaluated")) is not int or not 1<=payload["evaluated"]<=limit):
        return False
    def valid_counts(x):
        return isinstance(x,dict) and all(k in STATES and type(v) is int and 0<=v<=limit for k,v in x.items())
    groups=payload.get("by_split")
    counts=payload.get("totals")
    if (not isinstance(groups,dict) or set(groups)!={"development","acceptance"}
            or not all(valid_counts(v) for v in groups.values()) or not valid_counts(counts)
            or Counter(groups["development"])+Counter(groups["acceptance"])!=Counter(counts)
            or sum(counts.values())!=payload["evaluated"]):
        return False
    dev=groups["development"]
    work=payload.get("development_worklist")
    if not isinstance(work,list) or len(work)!=sum(v for k,v in dev.items() if k!="PASS"):
        return False
    seen=set()
    for row in work:
        if (not isinstance(row,dict) or not isinstance(row.get("entity_id"),str)
                or not ID.fullmatch(row["entity_id"]) or Manifest.split(row["entity_id"])!="development"
                or not isinstance(row.get("claim_id"),str) or not ID.fullmatch(row["claim_id"])
                or row["claim_id"] in seen or type(row.get("revision")) is not int or row["revision"]<1
                or row.get("domain") not in DOMAINS or row.get("result") not in STATES-{"PASS"}
                or row.get("status")!="REVIEW_EXISTING_RETRIEVAL"
                or row.get("publication_authorized") is not False
                or row.get("source_collection_authorized") is not False):
            return False
        seen.add(row["claim_id"])
    return True
