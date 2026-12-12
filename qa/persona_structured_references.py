"""Bounded Wikidata reference lineage discovery, not new approved facts.

One batch API request across the exact page-linked IDs already observed.
A wiki sitelink and label match are identity leads, never scope verification.
Wikimedia sources share lineage. External citations are pointers only: no
automatic external fetch, copying, or publication.
"""
import re
from urllib.parse import urlsplit
from public_apis import PublicProvider
from provider_budget import provider_budget
from source_registry import get_source, allowed_for_auto
from source_independence_engine import SourceIndependenceEngine
from knowledge_recognition import normalize

BASE="https://www.wikidata.org"
MAX_IDS=6
PROPERTIES={"P31","P17","P131","P571","P625","P1435"}
QID=re.compile(r"Q[1-9][0-9]{0,15}")
# Do not expose arbitrary user-authored links. Retain only exact HTTPS
# reference pointers to registered public authority hosts; do not fetch.
def authority_host_registry():
    # Alias hosts are the explicitly known publishers of the respective
    # registry entries, not arbitrary .gov.vn domains. Review-only.
    hosts={urlsplit(get_source(source)["base_url"]).hostname:source for source in (
        "vietnam_tourism_database","vietnam_heritage_database",
        "vietnam_statistics_yearbooks","unesco_world_heritage_list",
        "vietnam_tourism_platform")}
    hosts.update({"dsvh.gov.vn":"vietnam_heritage_database",
                  "vietnamtourism.gov.vn":"vietnam_tourism_database",
                  "www.vietnamtourism.gov.vn":"vietnam_tourism_database",
                  "www.dsvh.gov.vn":"vietnam_heritage_database"})
    return hosts

def authority_hosts():
    return set(authority_host_registry())

def review_url(url,hosts):
    if not isinstance(url,str) or len(url)>500 or any(ord(c)<33 for c in url):
        return None
    try:
        p=urlsplit(url)
        if (p.scheme!="https" or p.hostname not in hosts or p.username or p.password
                or p.port not in (None,443) or not p.path or p.path=="/"
                or p.query or p.fragment or "%" in p.path
                or any(x in (".","..") for x in p.path.split("/"))):
            return None
    except ValueError:
        return None
    return url

def _mapping(value):
    return value if isinstance(value,dict) else {}

def _sequence(value):
    return value if isinstance(value,list) else []

def summarize_entity(record,read,hosts):
    qid=read.get("wikidata_id")
    if not isinstance(record,dict) or not isinstance(qid,str) or not QID.fullmatch(qid) or record.get("id")!=qid or "missing" in record:
        return None
    rev=record.get("lastrevid")
    if type(rev) is not int or rev<=0:
        return None
    title=_mapping(_mapping(record.get("sitelinks")).get("viwiki")).get("title")
    if not isinstance(title,str) or normalize(title)!=normalize(read.get("title")):
        return None
    properties=[];leads=[]
    claims=record.get("claims") or {}
    if not isinstance(claims,dict):
        return None
    for prop in sorted(PROPERTIES):
        statements=claims.get(prop) or []
        if not isinstance(statements,list):continue
        for claim in statements[:12]:
            if not isinstance(claim,dict) or claim.get("rank")=="deprecated":
                continue
            snak=_mapping(claim.get("mainsnak"))
            if snak.get("property")!=prop or snak.get("snaktype")!="value":
                continue
            # No inferred dates, coordinates or public claim values. Record
            # the property and references for a later exact-scope review.
            refs=[]
            for ref in _sequence(claim.get("references"))[:8]:
                if not isinstance(ref,dict):continue
                for item in _sequence(_mapping(ref.get("snaks")).get("P854"))[:5]:
                    if not isinstance(item,dict):continue
                    u=review_url(_mapping(item.get("datavalue")).get("value"),hosts)
                    if u and u not in refs:refs.append(u)
                    if u and u not in leads and len(leads)<12:leads.append(u)
            properties.append({"property":prop,"statement_id":str(claim.get("id",""))[:100],
                               "authority_reference_urls":refs,"status":"HOLD_SCOPE_AND_CLAIM_REVIEW"})
    return {"qid":qid,"revision":rev,"revision_url":BASE+"/w/index.php?oldid="+str(rev),
            "sitelink_matches":True,"identity_verified":False,"claim_verified":False,
            "properties":properties,"authority_reference_urls":leads,
            "source_family":"wikimedia","independent_of_wikipedia":False,
            "status":"STRUCTURED_REFERENCE_ONLY"}

def collect_structured_references(research,provider=None):
    result={"policy":"SINGLE_BATCH_STRUCTURED_REFERENCE_ONLY","request_count":0,
            "successful_requests":0,"records":[],"structured_cases":0,
            "authority_lead_cases":0,"independent_verified_families":0,
            "verified_claims":0,"published_claims":0}
    if research.get("stopped_for_provider"):
        result["status"]="HOLD_PROVIDER_STOP";return result
    source=get_source("wikidata")
    if not allowed_for_auto("wikidata") or source.get("base_url")!=BASE+"/w/api.php":
        result["status"]="HOLD_SOURCE_POLICY";return result
    # A missing topical section does not invalidate an otherwise scoped,
    # revision-pinned article's linked entity as a discovery lead.
    rows=[]
    for row in _sequence(research.get("cases")):
        if not isinstance(row,dict) or row.get("status") not in {
                "HOLD_IDENTITY_AND_FULL_EVIDENCE_REVIEW","HOLD_TOPIC_SECTION_MISSING"}:
            continue
        read=_mapping(row.get("read"))
        qid=read.get("wikidata_id")
        revision=read.get("revision")
        if (read.get("disambiguation") or type(revision) is not int or revision<=0
                or not isinstance(qid,str) or not QID.fullmatch(qid)):
            continue
        rows.append(row)
    ids=list(dict.fromkeys(row["read"]["wikidata_id"] for row in rows))[:MAX_IDS]
    if not ids:
        result["status"]="HOLD_NO_LINKED_IDS";return result
    client=provider or PublicProvider("wikidata",BASE,source["attribution"])
    with provider_budget(12):
        data=client.get("/w/api.php",{"action":"wbgetentities","ids":"|".join(ids),
                "props":"claims|sitelinks|info","sitefilter":"viwiki","format":"json","maxlag":5},
                timeout=8,max_attempts=1,follow_redirects=False)
    result["request_count"]=1
    result["http_status"]=data.get("status_code")
    result["checked_at"]=data.get("fetched_at")
    raw=data.get("data")
    if data.get("ok") is not True or not isinstance(raw,dict) or raw.get("error") or not isinstance(raw.get("entities"),dict):
        result["status"]="HOLD_PROVIDER_OR_PAYLOAD";return result
    result["successful_requests"]=1
    hosts=authority_hosts()
    for row in rows:
        qid=row["read"]["wikidata_id"]
        if qid not in ids:continue
        summary=summarize_entity(raw["entities"].get(qid),row["read"],hosts)
        if summary:
            row["structured_reference"]=summary
            result["records"].append({"case_id":row["case_id"],**summary})
    result["structured_cases"]=len(result["records"])
    result["authority_lead_cases"]=sum(bool(r["authority_reference_urls"]) for r in result["records"])
    result["source_family_count"]=SourceIndependenceEngine().assess([{"source":"wikipedia"},{"source":"wikidata"}])["independent_source_families"]
    result["status"]="REFERENCE_REVIEW_REQUIRED"
    return result
