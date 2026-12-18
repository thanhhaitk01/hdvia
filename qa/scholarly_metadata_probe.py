"""Independent scholarly bibliography discovery, restricted to public QA topics.

One catalog-bound public query per run, no document fetch, private query, abstract, full text,
or claim promotion. Crossref is an index, not independent corroboration of
the publishers' claims. Keep source discovery and evidence review separate.
"""
import re
import unicodedata
from collections import Counter
from datetime import date
from functools import lru_cache
from knowledge_integrity import content_digest,record_bytes

BASE="https://api.crossref.org"
SELECT="DOI,title,publisher,type,issued"
# Fixed public topic strings, not user requests or sensitive personal data.
QUERIES=(
    ("dst:hoi-an","topic:18","Hoi An Vietnam cultural heritage","CULTURE"),
    ("dst:hue","topic:20","Hue Vietnam religious cultural heritage","RELIGION"),
    ("adm:48","topic:25","traditional craft villages handicraft pottery weaving Quang Nam Hoi An Vietnam","ECONOMY"),
)
POLICY_URL="https://www.crossref.org/documentation/retrieve-metadata/rest-api/"
ACCESS_URL="https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/"

def query_for_run(run_number):
    if type(run_number) is not int or run_number<1:
        raise ValueError("Invalid bibliography rotation")
    queries=QUERIES+national_queries()
    return queries[(run_number-1)%len(queries)]

def parameters(query):
    if query not in {r[2] for r in QUERIES+national_queries()}:
        raise ValueError("Unapproved public bibliography topic")
    return {"query.bibliographic":query,"rows":3,"select":SELECT}

def parse_metadata(raw):
    if not isinstance(raw,dict) or raw.get("status")!="ok" or raw.get("message-type")!="work-list":
        return []
    message=raw.get("message")
    items=message.get("items") if isinstance(message,dict) else None
    if not isinstance(items,list) or len(items)>3:
        return []
    rows={}
    def text(value,maxlen):
        return value if (isinstance(value,str) and 0<len(value)<=maxlen
                         and not any(ord(c)<32 or c in "<>" for c in value)) else None
    for item in items:
        if not isinstance(item,dict):
            continue
        doi=item.get("DOI")
        if not isinstance(doi,str) or not re.fullmatch(r"10\.[0-9]{4,9}/[A-Za-z0-9._;()/:+-]{1,180}",doi):
            continue
        doi=doi.lower()
        titles=item.get("title")
        title=text(titles[0],400) if isinstance(titles,list) and titles else None
        publisher=text(item.get("publisher"),200)
        kind=text(item.get("type"),60)
        issued=item.get("issued")
        parts=issued.get("date-parts") if isinstance(issued,dict) else None
        year=parts[0][0] if isinstance(parts,list) and parts and isinstance(parts[0],list) and parts[0] else None
        if not (title and publisher and kind and type(year) is int and 1400<=year<=date.today().year):
            continue
        row={"doi":doi,"title":title,"publisher":publisher,"type":kind,"year":year,
             "locator":"https://doi.org/"+doi,"status":"BIBLIOGRAPHY_RELEVANCE_REVIEW_REQUIRED",
             "full_text_read":False,"document_reuse_verified":False,
             "claim_verified":False,"publication_authorized":False}
        if doi in rows and rows[doi]!=row:
            # Conflicting metadata does not get silently merged.
            return []
        rows[doi]=row
    return list(rows.values())

# Fixed, bilingual bibliographic relevance hints. Title matching is a
# screening signal only; no claim, geographic mapping or full-text inference.
TITLE_HINTS={
    "topic:18":("cultural heritage","world heritage","culinary heritage","culture","customs","van hoa","di san","phong tuc"),
    "topic:20":("religion","religious","buddhism","buddhist","belief","temple","worship","tin nguong","ton giao","phat giao"),
    "topic:25":("craft","crafts","handicraft","handicrafts","pottery","weaving","ceramics","artisan","artisans","lang nghe","thu cong","gom","det"),
    "topic:27":("architecture","architectural","built heritage","historic buildings","kien truc","cong trinh"),
    "topic:19":("festival","festivals","ritual","rituals","le hoi","nghi le"),
}
PLACE_HINTS={
    "dst:hoi-an":("hoi an",),
    "dst:hue":("hue",),
    "adm:48":("quang nam","hoi an","da nang"),
}

def _normalized(value):
    raw=unicodedata.normalize("NFKD",value.casefold()).replace("đ","d")
    return " "+" ".join(re.findall(r"[a-z0-9]+","".join(c for c in raw if not unicodedata.combining(c))))+" "

@lru_cache(maxsize=1)
def national_subjects():
    from province_data import PROVINCES_CURRENT
    subjects={}
    for province in PROVINCES_CURRENT:
        code=str(province["code"])
        if not re.fullmatch(r"[0-9]{2}",code) or "adm:"+code in subjects:
            raise ValueError("Invalid provincial bibliography identity")
        name=re.sub(r"^(?:tinh|thanh pho) ","",_normalized(province["name"]).strip())
        if not name:
            raise ValueError("Missing provincial bibliography name")
        subjects["adm:"+code]=name
    if len(subjects)!=34:
        raise ValueError("Incomplete current provincial bibliography scope")
    return subjects

@lru_cache(maxsize=1)
def national_queries():
    subjects=sorted(national_subjects().items())
    facets=(("topic:18","cultural heritage customs","CULTURE"),
            ("topic:25","traditional craft villages handicrafts","ECONOMY"),
            ("topic:27","historic architecture built heritage","ARCHITECTURE"),
            ("topic:19","traditional festivals rituals","FESTIVAL"))
    # Each pass visits every province once. Vary the topic within each pass
    # and preserve exact administrative identity as a review target only.
    return tuple((eid,facet,f"{name} Vietnam {terms}",domain)
                 for cycle in range(len(facets))
                 for pos,(eid,name) in enumerate(subjects)
                 for facet,terms,domain in [facets[(pos+cycle)%len(facets)]])

def screen_relevance(row,entity_id,topic_id):
    title=_normalized(row["title"])
    # Historical place aliases remain leads, not evidence of modern scope.
    hints=PLACE_HINTS.get(entity_id) or (national_subjects()[entity_id],)
    subject=[v for v in hints if " "+v+" " in title]
    topic=[v for v in TITLE_HINTS[topic_id] if " "+v+" " in title]
    state=("TITLE_SCOPE_AND_TOPIC_MATCH_REVIEW_REQUIRED" if subject and topic else
           "HOLD_TITLE_SCOPE_UNCONFIRMED" if topic else
           "HOLD_TITLE_TOPIC_UNCONFIRMED" if subject else "HOLD_TITLE_RELEVANCE_UNCONFIRMED")
    return {**row,"title_screen":{"state":state,"subject_hints":subject,"topic_hints":topic,
                                 "scope_verified":False,"claim_verified":False}}

def run_probe(run_number,provider_factory=None):
    from public_apis import PublicProvider
    eid,topic,query,domain=query_for_run(run_number)
    provider=(provider_factory or PublicProvider)("crossref_scholarly_metadata",BASE,"Crossref")
    response=provider.get("/works",parameters(query),timeout=5,max_attempts=1,follow_redirects=False)
    ok=response.get("ok") is True and response.get("status_code")==200
    rows=[screen_relevance(r,eid,topic) for r in parse_metadata(response.get("data"))] if ok else []
    # The same bibliographic work may appear under different DOIs and
    # publishers. A normalized matching title is a review cluster, not
    # proof of independence. Do not discard original metadata.
    from collections import defaultdict
    clusters=defaultdict(list)
    for row in rows:
        clusters[_normalized(row["title"])].append(row["doi"])
    matches=sum(r["title_screen"]["state"]=="TITLE_SCOPE_AND_TOPIC_MATCH_REVIEW_REQUIRED" for r in rows)
    relevant_clusters=len({_normalized(r["title"]) for r in rows
        if r["title_screen"]["state"]=="TITLE_SCOPE_AND_TOPIC_MATCH_REVIEW_REQUIRED"})
    return {"policy":"PUBLIC_BIBLIOGRAPHY_DISCOVERY_QA_ONLY","entity_id":eid,"topic_id":topic,
            "domain":domain,"query":query,"http_status":response.get("status_code"),
            "rotation_size":len(QUERIES)+len(national_queries()),"national_provinces":len(national_subjects()),
            "http_ok":ok,"metadata_count":len(rows),"metadata":rows,
            "metadata_sha256":content_digest(record_bytes({"rows":rows})),
            "title_relevant_candidates":matches,
            "title_relevant_clusters":relevant_clusters,
            "possible_duplicate_work_clusters":[ids for ids in clusters.values() if len(ids)>1],
            "title_screen_states":dict(Counter(r["title_screen"]["state"] for r in rows)),
            "state":("WAIT_DOCUMENT_RELEVANCE_AND_RIGHTS_REVIEW" if matches else
                     "HOLD_RELEVANCE_AND_REFINE_QUERY" if rows else "NO_USABLE_METADATA"),
            "policy_urls":[POLICY_URL,ACCESS_URL],"new_verified_facts":0,
            "independent_claim_support":False,"production_writes":0,
            "publication_authorized":False}
