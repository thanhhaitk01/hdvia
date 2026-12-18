"""Offline publisher document normalization trial for release 1.0.0.

This adapter accepts only in-process synthetic fixture envelopes inside exact
disposable CI. It does not implement live transport, grant source access, or
pretend a catalogue locator identifies an individual verified document.
"""
from __future__ import annotations
import hashlib
import json

ADAPTERS={
    "unesco_world_heritage_list": "https://whc.unesco.org/en/list",
    "vn_designated_monuments": "https://dsvh.gov.vn/danh-muc-di-tich-quoc-gia-dac-biet-1752",
}
DOMAINS={"HISTORY","CULTURE","ARCHITECTURE"}
TOPICS={"topic:09","topic:16","topic:18","topic:27"}

# These are proposed interchange profiles for reviewed exports, not claims
# about a publisher's currently available native API or document format.
FIXTURE_FORMATS={"unesco_world_heritage_list":"XML_REVIEW_EXPORT_V1",
                 "vn_designated_monuments":"CSV_REVIEW_EXPORT_V1"}
FIELDS=("synthetic","locator","entity_id","topic_id","record_id","label")
MAX_BYTES=16384


def decode_fixture_document(source, envelope):
    """Strict, bounded raw-byte normalization; no network, no file I/O.

    Only a synthetic reviewed-export schema is accepted in this trial.
    Verify byte digest before parsing; no XML entities, repeated fields,
    arbitrary URL fetching, or unbounded rows. Return None for bad input.
    """
    import csv
    import io
    import xml.etree.ElementTree as ET
    if (source not in FIXTURE_FORMATS or not isinstance(envelope,dict)
            or set(envelope)!={"format","body","sha256"}
            or envelope["format"]!=FIXTURE_FORMATS[source]
            or not isinstance(envelope["body"],bytes)
            or not 0<len(envelope["body"])<=MAX_BYTES
            or hashlib.sha256(envelope["body"]).hexdigest()!=envelope["sha256"]):
        return None
    raw=envelope["body"]
    try:
        content=raw.decode("utf-8",errors="strict")
        if any(ord(c)<32 and c not in "\r\n\t" for c in content):
            return None
        if envelope["format"]=="XML_REVIEW_EXPORT_V1":
            if "<!" in content or "<?" in content:
                return None
            root=ET.fromstring(content)
            if (root.tag!="review_record" or root.attrib or (root.text or "").strip()
                    or tuple(child.tag for child in root)!=FIELDS
                    or any(child.attrib or len(child) or (child.tail or "").strip() for child in root)):
                return None
            doc={child.tag:child.text or "" for child in root}
        else:
            rows=list(csv.reader(io.StringIO(content,newline=""),strict=True))
            if len(rows)!=2 or tuple(rows[0])!=FIELDS or len(rows[1])!=len(FIELDS):
                return None
            doc=dict(zip(FIELDS,rows[1]))
        if doc["synthetic"]!="true":
            return None
        doc["synthetic"]=True
        return doc
    except (UnicodeError,ValueError,ET.ParseError,csv.Error):
        return None


def capabilities(task):
    from source_registry import SOURCES, source_keys_for
    from source_independence_engine import SourceIndependenceEngine
    domain=task.get("domain")
    families=SourceIndependenceEngine()
    return [{"source":key,"catalogue_locator":locator,"family":families.family(key),
             "state":"OFFLINE_FIXTURE_NORMALIZER_ONLY","trial_export_format":FIXTURE_FORMATS[key],
             "native_publisher_format_verified":False,"live_access_authorized":False,
             "publication_authorized":False}
            for key,locator in ADAPTERS.items()
            if domain in DOMAINS and key in source_keys_for(domain)
            and locator in SOURCES[key].get("resource_urls",[])
            and SOURCES[key].get("kind")=="OFFICIAL_PUBLIC_REFERENCE"]


def require_fixture_dispatch(orch):
    """Explicit QA-only dispatcher: require a clean epoch and byte fixtures."""
    from qa.clean_foundation_research import shared_store
    from source_research_engine import SourceResearchEngine
    from psycopg.conninfo import conninfo_to_dict
    shared=shared_store(orch)
    if not conninfo_to_dict(shared._ledger._dsn)["user"].startswith("hdvia_qa_worker_"):
        raise RuntimeError("Distinct limited official fixture worker required")
    collector=orch.collector
    fixtures=getattr(collector,"_qa_official_fixtures",None)
    if (type(collector) is not SourceResearchEngine or not isinstance(fixtures,dict)
            or not fixtures or not set(fixtures)<=set(ADAPTERS)
            or any(decode_fixture_document(key,value) is None for key,value in fixtures.items())):
        raise RuntimeError("Validated offline official fixture collector required")
    return fixtures


def eligible_fixture_task(task, fixtures):
    """Only a single exact topic and explicitly permitted offline adapters.

    A multi-scope task cannot be bound to a single-topic completion record.
    Never use fixture support to widen an allowlist or admit a live task.
    """
    from research_brain import requested_claim_scopes, task_identity
    scopes=requested_claim_scopes(task)
    allow=task.get("review_source_allowlist")
    if (task.get("review_lane") is not True or task.get("publication_authorized") is not False
            or task.get("task_id")!=task_identity(task)
            or len(scopes)!=1 or scopes[0]!={
                "entity_id":task.get("entity_id"),"topic_id":task.get("topic_id")}
            or not isinstance(allow,list) or not allow
            or not all(isinstance(key,str) and key in fixtures for key in allow)
            or len(set(allow))!=len(allow)):
        return False
    result=collect_fixture(task,fixtures,limit=len(allow))
    return result["observation_count"]==len(allow)


def collect_fixture(task, fixtures, *, limit):
    """Exercise exact source routing and normalize reference candidates only.

    No network method, no caller-controlled URL fetch, no durable policy
    override. Synthetic source envelopes are provided by test code, never
    by an ordinary task. Results cannot enter verified claims.
    """
    import os
    from qa.clean_foundation_research import require_scope
    from research_brain import requested_claim_scopes, task_identity, claim_qualifiers
    require_scope(os.environ)
    result={"ok":False,"execution_ok":False,"sources":[],"observations":[],
            "observation_count":0,"coordinate_resolution":"NOT_REQUESTED",
            "reference_review":{"status":"HOLD_OFFICIAL_DOCUMENT_REVIEW",
                "reference_only":True,"network_reachable":False,"article_read":False,
                "claim_verified":False,"publication_authorized":False,"reference_count":0},
            "official_adapter_trial":{"state":"ISOLATED_QA_FIXTURE_ONLY","external_calls":0,
                "live_access_authorized":False,"publication_authorized":False,
                "families":[],"accepted_reference_count":0}}
    scopes=requested_claim_scopes(task)
    topics={s["topic_id"] for s in scopes}
    allow=task.get("review_source_allowlist")
    if (not scopes or not topics<=TOPICS or claim_qualifiers(task) or task.get("related_entity_id")
            or task.get("task_id")!=task_identity(task)
            or task.get("review_lane") is not True or task.get("review_only") is True
            or task.get("execution_authorized") is not True or task.get("source_read_authorized") is not True
            or task.get("publication_policy")!="REVIEW_REQUIRED"
            or task.get("curator_approved_for_publication") is not False
            or task.get("national_scope_id") or str(task.get("question_id") or "").startswith("national:")
            or not isinstance(allow,list) or not all(isinstance(k,str) for k in allow)
            or type(limit) is not int or not 1<=limit<=10 or not isinstance(fixtures,dict)):
        return result
    from knowledge_recognition import recognize
    recognition=recognize(task.get("entity") or "")
    subjects=recognition.get("entities") or []
    if (len(subjects)!=1 or recognition.get("ambiguities") or recognition.get("unresolved_specific")
            or subjects[0].get("entity_id")!=task.get("entity_id")
            or subjects[0].get("name")!=task.get("entity")
            or subjects[0].get("recognition_status")=="PENDING_OFFICIAL_RECONCILIATION"):
        return result
    accepted=[]
    families=set()
    for cap in [c for c in capabilities(task) if c["source"] in allow][:limit]:
        key=cap["source"]
        doc=fixtures.get(key)
        raw_digest=None
        if isinstance(doc,dict) and "body" in doc:
            envelope=doc
            doc=decode_fixture_document(key,envelope)
            if doc is not None:
                raw_digest=envelope["sha256"]
        if (not isinstance(doc,dict) or set(doc)!={"synthetic","locator","entity_id","topic_id","record_id","label"}
                or doc["synthetic"] is not True or doc["locator"]!=cap["catalogue_locator"]
                or doc["entity_id"]!=task["entity_id"] or doc["topic_id"] not in topics
                or any(not isinstance(doc[k],str) or not 0<len(doc[k])<=160
                       or any(ord(c)<32 for c in doc[k]) for k in ("record_id","label"))
                or not doc["record_id"].startswith("qa:")):
            continue
        digest=hashlib.sha256(json.dumps(doc,ensure_ascii=False,sort_keys=True,
                                        separators=(",",":")).encode()).hexdigest()
        accepted.append({"source":key,"source_family":cap["family"],
            "source_url":cap["catalogue_locator"],"entity_id":doc["entity_id"],
            "entity":task["entity"],"topic_id":doc["topic_id"],"domain":task["domain"],
            "question":task["question"],"confidence":0.0,"reference_only":True,
            "claim_verified":False,"publication_authorized":False,
            "value":{"reference_only":True,"synthetic":True,"record_id":doc["record_id"],
                     "label":doc["label"],"document_sha256":digest,
                     **({"raw_document_sha256":raw_digest,
                         "export_format":FIXTURE_FORMATS[key]} if raw_digest else {})}})
        families.add(cap["family"])
    result["observations"]=accepted
    result["observation_count"]=len(accepted)
    result["reference_review"]["reference_count"]=len(accepted)
    result["official_adapter_trial"].update(families=sorted(families),accepted_reference_count=len(accepted))
    return result
