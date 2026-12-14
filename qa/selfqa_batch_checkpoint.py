"""Replay prior successful QA artifacts as held reference metadata only."""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from selfqa_research_queue import require, digest

PREVIOUS=Path("qa-results/batch-previous/selfqa-batch-execution.json")
SHA=re.compile(r"[0-9a-f]{64}")
COMMIT=re.compile(r"[0-9a-f]{40}")
QID=re.compile(r"Q[1-9][0-9]{0,15}")
RETRY_DELAY=timedelta(hours=24)
MAX_BYTES=4_000_000

def _is(value,pattern):
    return isinstance(value,str) and pattern.fullmatch(value) is not None

def _timestamp(value):
    require(isinstance(value,str),"Invalid reference timestamp")
    stamp=datetime.fromisoformat(value)
    require(stamp.tzinfo is not None,"Missing reference timezone")
    return stamp

def restore(doc, *, expected_sha, expected_run, stable_subjects, media_subjects, now):
    require(_is(expected_sha,COMMIT) and type(expected_run) is int and expected_run>0
            and doc.get("target_sha")==expected_sha and _is(doc.get("report_sha256"),SHA)
            and doc.get("policy")=="ISOLATED_BATCH_EXECUTION_REFERENCE_ONLY"
            and all(doc.get(k)==0 for k in ("production_writes","paid_ai_calls","score_delta"))
            and doc.get("formal_acceptance")=="LOCKED","Prior batch lineage mismatch")
    stable=doc["stable_reference"]
    media=doc["media_reference"]
    require((doc.get("reference_replay") or {}).get("state")!="HOLD_PREVIOUS_REFERENCE_RECEIPT"
            and stable.get("state")!="HOLD_PREVIOUS_REFERENCE_RECEIPT"
            and media.get("state")!="HOLD_PREVIOUS_REFERENCE_RECEIPT","Unresolved previous receipt")
    require(doc.get("reference_checkpoint") is not None or
            (stable.get("external_calls") in (1,2) and stable.get("claim_verified") is False),
            "No genuine prior acquisition")

    require(isinstance(stable.get("rows"),list) and len(stable["rows"])<=8
            and isinstance(media.get("rows"),list) and len(media["rows"])<=8,"Invalid prior inventory")
    # No reference from a different or changed local identity may survive.
    expected={r["entity_id"]:r["name"] for r in stable_subjects}
    retained=[]
    ids={}
    for row in stable["rows"]:
        require(isinstance(row,dict),"Invalid stable row")
        eid=row.get("entity_id")
        if eid not in expected or row.get("name")!=expected[eid]:
            continue
        rev=row.get("revision")
        if type(rev) is not int or rev<=0:
            continue
        require(stable.get("claim_verified") is False and stable.get("publication_authorized") is False
                and row.get("source_url")=="https://vi.wikipedia.org/w/index.php?oldid="+str(rev)
                and eid not in ids and row.get("state") in
                {"HOLD_CLAIM_REVIEW","HOLD_TOPIC_SECTION_MISSING"},"Invalid stable reference")
        signals=row.get("section_signals")
        require(isinstance(signals,list) and len(signals)<=5,"Invalid section signals")
        clean=[]
        for signal in signals:
            require(isinstance(signal,dict) and _is(signal.get("body_sha256"),SHA)
                    and isinstance(signal.get("heading"),str) and len(signal["heading"])<=160
                    and type(signal.get("heading_level")) is int and 2<=signal["heading_level"]<=6
                    and type(signal.get("body_chars")) is int and 40<=signal["body_chars"]<=500000
                    and signal.get("review_status")=="SECTION_CANDIDATE_ONLY","Invalid section digest")
            clean.append({k:signal[k] for k in ("heading","heading_level","body_chars","body_sha256","review_status")})
        qid=row.get("provider_qid_lead")
        require(qid is None or _is(qid,QID),"Invalid QID")
        ids[eid]=qid
        retained.append({k:row[k] for k in ("entity_id","name","state","source_url","revision")}
                        | {"section_signals":clean,"provider_qid_lead":qid})
    cross=[]
    seen=set()
    for row in media["rows"]:
        require(isinstance(row,dict),"Invalid media row")
        eid=row.get("entity_id")
        if eid not in ids or eid not in media_subjects or row.get("subject")!=media_subjects[eid]:
            continue
        require(eid not in seen and media.get("identity_verified") is False
                and media.get("pixel_verified") is False and media.get("publication_authorized") is False
                and row.get("identity_verified") is False and row.get("publication_authorized") is False
                and _is(row.get("provider_qid_lead"),QID) and row["provider_qid_lead"]==ids[eid]
                and type(row.get("provider_id_agrees")) is bool,"Invalid cross-reference")
        seen.add(eid)
        # Keep only held association metadata. Re-fetch rights on a future
        # authorized media review; never interpret cached metadata as approval.
        candidates=[]
        for candidate in row.get("candidates",[]):
            require(isinstance(candidate,dict) and candidate.get("qid")==ids[eid]
                    and row["provider_id_agrees"] is True
                    and all(candidate.get(k) is False for k in ("pixel_verified","verified","published"))
                    and _is(candidate.get("file_sha1"),COMMIT)
                    and isinstance(candidate.get("filename"),str) and 0<len(candidate["filename"])<=240
                    and not any(c in candidate["filename"] for c in "|\r\n\x00")
                    and candidate.get("state")=="HOLD_PIXEL_IDENTITY_AND_RECENCY","Invalid media candidate")
            from urllib.parse import quote
            require(candidate.get("source_url")=="https://commons.wikimedia.org/wiki/"+quote(("File:"+candidate["filename"]).replace(" ","_"))
                    and candidate.get("wikidata_url")=="https://www.wikidata.org/wiki/"+ids[eid],
                    "Invalid retained media locator")
            candidates.append({k:candidate[k] for k in ("qid","filename","source_url","wikidata_url","file_sha1","state")}
                              | {"pixel_verified":False,"verified":False,"published":False,
                                 "rights_metadata_eligible":False,"rights_recheck_required":True})
        require(len(candidates)<=2,"Media candidate limit")
        cross.append({"entity_id":eid,"subject":row["subject"],"provider_qid_lead":ids[eid],
                      "provider_id_agrees":row["provider_id_agrees"],"identity_verified":False,
                      "publication_authorized":False,"candidates":candidates})
    old=doc.get("reference_checkpoint")
    if old is None:
        # Legacy artifacts did not retain an observed timestamp. Start the
        # conservative cooldown now rather than inventing an earlier time.
        lineage={"origin_sha":expected_sha,"origin_run_id":expected_run,
                 "last_attempt_at":now.isoformat(),"legacy_timestamp_unknown":True}
    else:
        require(isinstance(old,dict) and _is(old.get("origin_sha"),COMMIT)
                and type(old.get("origin_run_id")) is int and 0<old["origin_run_id"]<=expected_run
                and _timestamp(old.get("last_attempt_at"))<=now,"Invalid retained lineage")
        lineage={k:old[k] for k in ("origin_sha","origin_run_id","last_attempt_at")}
        lineage["legacy_timestamp_unknown"]=old.get("legacy_timestamp_unknown") is True
    result_stable={"subjects":len(expected),"external_calls":0,"rows":retained,
                   "state":"RETAINED_REFERENCE_ONLY","claim_verified":False,"publication_authorized":False}
    result_media={"subjects":len(cross),"matched_provider_ids":sum(r["provider_id_agrees"] for r in cross),
                  "media_candidates":sum(len(r["candidates"]) for r in cross),"external_calls":0,"rows":cross,
                  "state":media.get("state") if media.get("state") in
                   {"WIKIDATA_UNAVAILABLE","COMMONS_UNAVAILABLE","BUDGET_EXHAUSTED","HOLD_PIXEL_IDENTITY_AND_RECENCY",
                    "NO_STRUCTURED_IMAGE_LINK","HOLD_PROVIDER_ID_RECONCILIATION","CROSS_REFERENCE_UNAVAILABLE"}
                   else "RETAINED_REFERENCE_ONLY",
                  "identity_verified":False,"pixel_verified":False,"publication_authorized":False}
    return result_stable,result_media,lineage

def load_previous(stable_subjects,media_subjects,*,now):
    sha=os.environ.get("HDVIA_BATCH_PREVIOUS_SHA","")
    rid=os.environ.get("HDVIA_BATCH_PREVIOUS_ID","")
    if not (sha or rid):
        return None,"NO_PREVIOUS_SELECTION"
    try:
        require(rid.isdecimal(),"Invalid previous run")
        with PREVIOUS.open("rb") as stream:
            raw=stream.read(MAX_BYTES+1)
        require(len(raw)<=MAX_BYTES,"Prior artifact size")
        restored=restore(json.loads(raw),expected_sha=sha,expected_run=int(rid),
                         stable_subjects=stable_subjects,media_subjects=media_subjects,now=now)
        return (*restored,digest(raw)),"RETAINED"
    except (OSError,ValueError,TypeError,AttributeError,KeyError,OverflowError):
        return None,"HOLD_PREVIOUS_REFERENCE_RECEIPT"

def retry_due(media,lineage,*,now):
    return (media["state"] in {"WIKIDATA_UNAVAILABLE","COMMONS_UNAVAILABLE","BUDGET_EXHAUSTED"}
            and media["matched_provider_ids"]>0
            and now-_timestamp(lineage["last_attempt_at"])>=RETRY_DELAY)
