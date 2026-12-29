"""Limited source-bound locality bridge for unmapped cultural/agricultural sites.

A reviewed source must name the requested site, its registered parent and the
specific relation. This is not a new entity or administrative-geocode assertion.
The complete bounded topic inventory is checked, not just a ranked shortlist.
"""
import re
from adaptive_cognition import title_key
from knowledge_recognition import normalize
from knowledge_claims import has_public_evidence
from semantic_relation_graph import _eligible

MAX_ROWS = 2000
_NAME = r"[^\W\d_]+(?:[ -][^\W\d_]+){0,7}"
_AGRI = re.compile(rf"người trồng rau (?P<site>{_NAME}) (?:tận dụng|sử dụng|dùng) nguồn phân bón nào từ sông")
_CRAFT = re.compile(rf"ở (?P<site>{_NAME}), người (?P<group>{_NAME}) (?:gìn giữ|duy trì|bảo tồn) nghề thủ công nào")
_BAD = re.compile(r"\b(?:không|chưa|hay|hoặc|khác|này|đó|kia|mọi|nào|và)\b")
_TOPIC="topic:25"
_DOMAINS={"PEOPLE","CULTURE"}

def frame(query):
    if not isinstance(query,str) or not 0<len(query)<=220:
        return None
    q=title_key(query).removesuffix("?").strip()
    for pattern,kind in ((_AGRI,"AGRICULTURAL_RESOURCE"),(_CRAFT,"TRADITIONAL_CRAFT")):
        m=pattern.fullmatch(q)
        if m and not any(_BAD.search(v) for v in m.groupdict().values()):
            return {"predicate":kind,**m.groupdict()}
    return None

def plan(query,recognize):
    f=frame(query)
    if not f:
        return None
    r=recognize(query)
    if (r.get("purpose")!="LOOKUP" or r.get("entities") or r.get("ambiguities")
            or r.get("unresolved_specific")):
        return None
    return f

def _projection(f,row):
    # Exact accented site and canonical locality, with explicit punctuation.
    site=re.escape(f["site"]); parent=re.escape(title_key(row.get("entity")))
    if not parent:
        return None
    val=row.get("value")
    if not isinstance(val,str) or len(val)>450:
        return None
    v=title_key(val).removesuffix(".")
    if f["predicate"]=="AGRICULTURAL_RESOURCE":
        p=rf"người trồng rau ở {site}, {parent} (?:dùng|sử dụng|tận dụng) (?P<object>{_NAME}) lấy từ sông để bón cho rau"
    else:
        group=re.escape(f["group"])
        p=rf"ở {site}(?: thuộc vùng {_NAME})?, {parent}, người {group} (?:duy trì|gìn giữ|bảo tồn) nghề (?P<object>{_NAME})"
    m=re.fullmatch(p,v)
    if not m or _BAD.search(m["object"]):
        return None
    return m["object"]

def recover(f,index,recognize,confirm):
    rows=[]
    # Do not walk any large inventory on the request path.
    if len(index)>MAX_ROWS:
        return None
    for (_,topic),group in index.items():
        if topic==_TOPIC:
            if len(rows)+len(group)>MAX_ROWS:
                return None
            rows.extend(group)
    hits=[]
    for row in rows:
        if not has_public_evidence(row):
            continue
        value=normalize(row.get("value"))
        same_frame=frame(row.get("question"))==f
        same_site=" "+f["site"]+" " in " "+value+" "
        relevant=(("trồng rau" in value or "phân bón" in value) if f["predicate"]=="AGRICULTURAL_RESOURCE"
                  else ("nghề" in value and " "+f["group"]+" " in " "+value+" "))
        if not same_frame and not (same_site and relevant):
            continue
        # With the same subject and predicate, even an alternative question
        # or an unparsed assertion blocks automatic projection.
        if not same_frame:
            return None
        obj=_projection(f,row)
        r=recognize(row.get("entity",""))
        entities=r.get("entities",[])
        if (not obj or len(entities)!=1 or r.get("ambiguities") or r.get("unresolved_specific")
                or entities[0].get("entity_id")!=row["entity_id"]
                or entities[0].get("name")!=row["entity"] or not entities[0].get("is_geographic")
                or not _eligible(row,{"entity":entities[0],"topics":{_TOPIC},"domains":_DOMAINS})):
            return None
        hits.append((row,obj,entities[0]))
    if len(hits)!=1:
        return None
    row,obj,entity=hits[0]
    refs=[{"knowledge_id":row["knowledge_id"],"revision":row["revision"]}]
    ids=[row["knowledge_id"]]
    if not confirm(row["entity_id"],_TOPIC,{"claim_ids":ids,"claim_revisions":refs}):
        return None
    e={"entity_id":row["entity_id"],"subject":f["site"],"claim_key":_TOPIC,
       "claim_slot":"locality:"+f["predicate"],"fact":row["value"],
       "source":"HDVIA Verified Knowledge Warehouse","confidence":"MEDIUM","status":"VERIFIED",
       "claim_ids":ids,"claim_revisions":refs,"source_urls":row["sources"]}
    return {"answer":row["value"],"confidence":"MEDIUM","data_status":"VERIFIED",
            "knowledge_evidence":[e],"sources":[e["source"]],"answer_scope_gaps":[],"scope_incomplete":False,
            "subjects":[{k:entity[k] for k in ("entity_id","entity_type","name")}],"intent":"CULTURE",
            "locality_relation":{"predicate":f["predicate"],"site":f["site"],"parent":row["entity"],
                "object":obj,"new_identity_created":False,"source_relation":"EXPLICIT_REVIEWED_ASSERTION"},
            "cognition":{"action":"LOOKUP","topics":[_TOPIC],"scope_mode":"REVIEWED_LOCALITY",
                "fulfilled":1,"total":1,"complete":True,
                "coverage":[{"entity_id":row["entity_id"],"subject":f["site"],"topic_id":_TOPIC,
                    "label":f["predicate"],"status":"AVAILABLE","fact_count":1,"conflict_count":0}],
                "synthesis":{"facts":1,"conflicts":0,"layout":"REVIEWED_LOCALITY"}}}
