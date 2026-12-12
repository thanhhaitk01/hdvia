"""Deterministic exact reference review tasks from observed public metadata.

This is a handoff to the source-access/claim-review lane, not an executable
crawler or approval. Retain exact entity, question, source locator, origin,
and revision. No production writes, new network calls or claims.
"""
import hashlib,json
from urllib.parse import urlsplit
from qa.persona_structured_references import authority_host_registry,review_url
from source_registry import get_source

MAX_TASKS_PER_CASE=6
# Publisher scope is only a first filter; even eligible links still need
# exact claim and date review. Census reports cannot answer trip suggestions.
SOURCE_DOMAINS={
    "vietnam_statistics_yearbooks":{"GEOGRAPHY","ADMIN","ECONOMY","POPULATION","STATISTICS"},
    "vietnam_tourism_database":{"TOURISM","DESTINATION","GUIDE","FOOD","CULTURE","FESTIVAL","SERVICE","NATURE"},
    "vietnam_tourism_platform":{"TOURISM","DESTINATION","GUIDE","FOOD","CULTURE","FESTIVAL","SERVICE","NATURE"},
    "vietnam_heritage_database":{"HISTORY","CULTURE","ARCHITECTURE","RELIGION","FESTIVAL","GUIDE","PEOPLE"},
    "unesco_world_heritage_list":{"HISTORY","CULTURE","ARCHITECTURE","GEOGRAPHY","NATURE","TOURISM","DESTINATION","GUIDE","RELIGION"},
}

def build_reference_tasks(row):
    if row.get("status") not in {"HOLD_IDENTITY_AND_FULL_EVIDENCE_REVIEW","HOLD_TOPIC_SECTION_MISSING"}:
        return []
    if not all(isinstance(row.get(k),str) and row[k] for k in ("entity_id","case_id","question","domain")):
        return []
    read=row.get("read") or {}
    if read.get("disambiguation") or type(read.get("revision")) is not int or read["revision"]<=0:
        return []
    registry=authority_host_registry()
    refs={}
    structured=row.get("structured_reference") or {}
    for source,origin,revision in (
        (structured.get("authority_reference_urls"),"WIKIDATA_STATEMENT_REFERENCE",structured.get("revision")),
        (read.get("authority_reference_urls"),"WIKIPEDIA_ARTICLE_LINK",read["revision"])):
        if not isinstance(source,list) or type(revision) is not int or revision<=0:continue
        for candidate in source[:12]:
            url=review_url(candidate,set(registry))
            if not url:continue
            evidence={"origin":origin,"revision":revision}
            origins=refs.setdefault(url,[])
            if evidence not in origins:origins.append(evidence)
    out=[]
    # Prioritize statement-level citations over unscoped article links.
    for url,origins in refs.items():
        if len(out)>=MAX_TASKS_PER_CASE:break
        source_id=registry[urlsplit(url).hostname]
        if row["domain"] not in SOURCE_DOMAINS.get(source_id,set()):
            continue
        source=get_source(source_id)
        if source.get("policy") not in {"DISCOVERY_ALLOWED_REVIEW_REQUIRED","MANUAL_REVIEW_ONLY"}:
            continue
        payload=[row["entity_id"],row["domain"],row["question"],url]
        key="review:"+hashlib.sha256(json.dumps(payload,ensure_ascii=False).encode()).hexdigest()[:24]
        out.append({"review_task_id":key,"parent_task_id":row.get("task_id"),
            "case_id":row["case_id"],"entity_id":row["entity_id"],
            "question":row["question"],"domain":row["domain"],
            "source_id":source_id,"source_url":url,"origins":origins,
            "access_policy":source["policy"],"source_family_hint":source.get("source_family"),
            "next_action":"REVIEW_ACCESS_THEN_EXACT_CLAIM_AND_SCOPE",
            "status":"HOLD_SOURCE_ACCESS_REVIEW","collected":False,
            "independence_verified":False,"claim_verified":False,
            "publication_authorized":False,"automatic_collection":False})
    return out
